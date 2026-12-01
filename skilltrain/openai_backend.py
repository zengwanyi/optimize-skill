"""OpenAI-compatible text and tool calls for the training workers."""
import json
import os
from pathlib import Path
import ssl
import subprocess
import time
import urllib.request
import urllib.error


def responses_payload(messages, model, tools=None):
    """Stateless Responses wire format; retain returned reasoning/tool items.

    https://developers.openai.com/api/reference/resources/responses/methods/create
    """
    items = []
    for message in messages:
        if '_responses_output' in message:
            items.extend(message['_responses_output'])
        elif message['role'] == 'tool':
            items.append({'type': 'function_call_output', 'call_id': message['tool_call_id'],
                          'output': message['content']})
        else:
            if message.get('content'):
                items.append({'role': message['role'], 'content': message['content']})
            for call in message.get('tool_calls') or []:
                items.append({'type': 'function_call', 'call_id': call['id'],
                              'name': call['function']['name'],
                              'arguments': call['function']['arguments']})
    payload = {'model': model, 'input': items, 'store': False,
               'include': ['reasoning.encrypted_content']}
    if tools:
        payload['tools'] = [{'type': 'function', **tool['function']} for tool in tools]
    return payload


def responses_message(result):
    if result.get('status') != 'completed' or result.get('error'):
        raise RuntimeError(f"Responses request not completed: {result.get('status')}; "
                           f"{result.get('incomplete_details') or result.get('error')}")
    output = result.get('output') or []
    texts = []; calls = []
    for item in output:
        if item.get('type') == 'message':
            if item.get('status') not in (None, 'completed'):
                raise RuntimeError('Responses message incomplete')
            for block in item.get('content', []):
                if block.get('type') == 'refusal':
                    raise RuntimeError('Model refused the request')
                if block.get('type') == 'output_text':
                    texts.append(block['text'])
        elif item.get('type') == 'function_call':
            calls.append({'id': item['call_id'], 'type': 'function',
                          'function': {'name': item['name'], 'arguments': item['arguments']}})
    if not texts and not calls:
        raise RuntimeError('Responses returned no text or tool call')
    return {'role': 'assistant', 'content': '\n'.join(texts), 'tool_calls': calls,
            '_responses_output': output, '_response_model': result.get('model')}


def request(messages, model, timeout, tools=None):
    wire = os.environ.get('SKILLTRAIN_WIRE_API', 'chat/completions')
    if wire == 'responses':
        payload = responses_payload(messages, model, tools)
    elif wire == 'chat/completions':
        payload = {'model': model, 'messages': messages}
        if tools:
            payload['tools'] = tools
    else:
        raise ValueError(f'Unsupported wire API: {wire}')
    thinking = os.environ.get('SKILLTRAIN_THINKING')
    if thinking and str(model).startswith('deepseek'):
        if thinking not in ('enabled', 'disabled'):
            raise ValueError('SKILLTRAIN_THINKING must be enabled or disabled')
        if wire == 'chat/completions':
            payload['thinking'] = {'type': thinking}
        elif thinking == 'disabled':
            payload['reasoning'] = {'effort': 'none'}
    key = os.environ.get('OPENAI_API_KEY', '')
    if not key or not key.isascii():
        raise RuntimeError('Set a valid OPENAI_API_KEY in the launch terminal.')
    req = urllib.request.Request(
        os.environ['OPENAI_BASE_URL'].rstrip('/') + '/' + wire,
        data=json.dumps(payload).encode(),
        headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + key})
    deadline = time.monotonic() + timeout
    for attempt in range(3):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError(f'{wire} request deadline exceeded')
        try:
            with urllib.request.urlopen(req, timeout=remaining) as response:
                result = json.load(response)
            break
        except urllib.error.HTTPError as error:
            detail = error.read(4096).decode('utf-8', errors='replace').replace(key, '[REDACTED]')
            error.close()
            request_id = error.headers.get('x-request-id', '') if error.headers else ''
            failure = RuntimeError(f'{wire} HTTP {error.code}: {detail or "[empty response body]"}'
                                   + (f' (request_id={request_id})' if request_id else ''))
            retryable = error.code in (408, 429, 500, 502, 503, 504)
            reason = f'HTTP {error.code}'
        except (urllib.error.URLError, TimeoutError, ConnectionError, ssl.SSLError) as error:
            failure = error
            # Certificate configuration failures need intervention, not retries.
            cause = error.reason if isinstance(error, urllib.error.URLError) else error
            retryable = not isinstance(cause, ssl.SSLCertVerificationError)
            reason = type(cause).__name__
        delay = 2 ** attempt
        if not retryable or attempt == 2 or deadline - time.monotonic() <= delay:
            raise failure from None
        print(f'[api] {reason}; retry {attempt + 2}/3 in {delay}s', flush=True)
        time.sleep(delay)
    if wire == 'responses':
        return responses_message(result)
    choice = result['choices'][0]
    if choice.get('finish_reason') == 'length':
        raise RuntimeError('Model response truncated; refusing incomplete training output.')
    return choice['message']


def text(prompt, model, timeout):
    return request([{'role': 'user', 'content': prompt}], model, timeout).get('content') or ''


def agent(prompt, model, timeout, workdir, log_path, *, read_roots=None, write_paths=None):
    restricted = read_roots is not None or write_paths is not None
    if restricted and (read_roots is None or write_paths is None):
        raise ValueError('Restricted agents require both read_roots and write_paths')
    allowed_reads = [Path(p).resolve() for p in (read_roots or [])]
    allowed_writes = {Path(p).resolve() for p in (write_paths or [])}
    definitions = [
        ('Read', 'Read a UTF-8 file. Always use this tool to read files.',
         {'file_path': {'type': 'string'}}),
        ('Write', 'Write a UTF-8 file, creating parent directories.',
         {'file_path': {'type': 'string'}, 'content': {'type': 'string'}}),
        ('Bash', 'Execute a shell command in the working directory. Use Read to read files.',
         {'command': {'type': 'string'}}),
    ]
    if restricted:
        definitions = [d for d in definitions if d[0] != 'Bash']
    tools = [{'type': 'function', 'function': {'name': name, 'description': description,
              'parameters': {'type': 'object', 'properties': fields,
                             'required': list(fields), 'additionalProperties': False}}}
             for name, description, fields in definitions]
    available = 'Read, Write' if restricted else 'Read, Write, Bash'
    messages = [{'role': 'system', 'content': f'Working directory: {workdir}. Use absolute file paths. Follow task file access restrictions. Use Read for all file reading. Available tools: {available}.'},
                {'role': 'user', 'content': prompt}]
    deadline = time.monotonic() + timeout
    def path(value):
        p = Path(value)
        return p if p.is_absolute() else workdir / p
    with log_path.open('w') as log:
        def emit(event):
            log.write(json.dumps(event, ensure_ascii=False) + '\n')
            log.flush()
        emit({'type': 'system', 'subtype': 'init', 'model': model})
        for turn in range(100):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError('Agent deadline exceeded')
            message = request(messages, model, remaining, tools)
            messages.append({k: v for k, v in message.items()
                             if k in ('role', 'content', 'tool_calls', '_responses_output')})
            calls = message.get('tool_calls') or []
            blocks = ([{'type': 'text', 'text': message['content']}] if message.get('content') else [])
            for call in calls:
                blocks.append({'type': 'tool_use', 'id': call['id'],
                               'name': call['function']['name'],
                               'input': json.loads(call['function']['arguments'])})
            emit({'type': 'assistant', 'message': {'content': blocks}})
            if not calls:
                emit({'type': 'result', 'num_turns': turn + 1})
                return 0
            for call in calls:
                name = call['function']['name']
                args = json.loads(call['function']['arguments'])
                try:
                    if name == 'Read':
                        target = path(args['file_path']).resolve()
                        if restricted and not any(target == root or root in target.parents for root in allowed_reads):
                            raise PermissionError('Read outside allowed inputs')
                        output = target.read_text()
                    elif name == 'Write':
                        target = path(args['file_path']).resolve()
                        if restricted and target not in allowed_writes:
                            raise PermissionError('Write outside designated output files')
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_text(args['content'])
                        output = 'Written.'
                    elif name == 'Bash':
                        if restricted:
                            raise PermissionError('Bash is disabled for restricted generation')
                        child_env = os.environ.copy()
                        for secret in ('OPENAI_API_KEY', 'ANTHROPIC_AUTH_TOKEN', 'ANTHROPIC_API_KEY'):
                            child_env.pop(secret, None)
                        proc = subprocess.run(args['command'], shell=True, cwd=workdir,
                                              capture_output=True, text=True, env=child_env,
                                              timeout=max(1, min(120, deadline-time.monotonic())))
                        output = f'exit={proc.returncode}\n{proc.stdout}\n{proc.stderr}'
                    else:
                        raise ValueError('Unknown tool')
                except Exception as error:
                    output = f'Tool failed: {error}'
                messages.append({'role': 'tool', 'tool_call_id': call['id'], 'content': output})
                emit({'type': 'user', 'message': {'content': [{'type': 'tool_result',
                      'tool_use_id': call['id'], 'content': output}]}})
    raise RuntimeError('Agent exceeded 100 turns')
