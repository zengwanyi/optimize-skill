"""Exact card-ID routing. Unknown selections are errors, never partial successes."""
from __future__ import annotations

import hashlib
import json
import re


ROUTER_VERSION = 'exact-card-ids-v3'
VALID_PATH = re.compile(r'(00_general_rules|01_craft_elements|02_genre_specifics)/[a-z0-9][a-z0-9_-]*\.md')


def card_id(path):
    if not isinstance(path, str) or not VALID_PATH.fullmatch(path):
        raise ValueError(f'Invalid library card path: {path}')
    return 'SC-' + hashlib.sha256(path.encode('utf-8')).hexdigest()[:16]


def make_catalog(available, parse_entry):
    result = []
    for path, text in sorted(available.items()):
        fields, _ = parse_entry(text)
        description = fields.get('description', '').strip()
        if not description:
            raise ValueError(f'Card lacks a description: {path}')
        result.append({'id': card_id(path), 'path': path, 'description': description,
                       'mandatory': path.startswith('00_general_rules/'),
                       'sha256': hashlib.sha256(text.encode('utf-8')).hexdigest()})
    if len({r['id'] for r in result}) != len(result):
        raise ValueError('Card ID collision')
    return result


def resolve_selection(payload, available, catalog):
    if not isinstance(payload, dict):
        raise ValueError('Router response must be an object')
    ids = payload.get('selected_ids')
    if not isinstance(ids, list) or any(not isinstance(x, str) for x in ids):
        raise ValueError('Router must return selected_ids as a list of catalog IDs')
    by_id = {row['id']: row for row in catalog}
    expected = {card_id(path): path for path in available}
    if {i: r['path'] for i, r in by_id.items()} != expected:
        raise ValueError('Catalog does not match the current frozen library')
    for row in catalog:
        if hashlib.sha256(available[row['path']].encode('utf-8')).hexdigest() != row['sha256']:
            raise ValueError('Catalog content hash does not match the frozen library')
    unknown = list(dict.fromkeys(x for x in ids if x not in by_id))
    if unknown:
        raise ValueError('Unresolved card IDs: ' + ', '.join(unknown))
    requested = list(dict.fromkeys(ids))
    loaded_ids = list(dict.fromkeys([row['id'] for row in catalog if row['mandatory']] + requested))
    paths = [by_id[x]['path'] for x in loaded_ids]
    snapshot = hashlib.sha256(json.dumps(available, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()
    trace = {'router_version': ROUTER_VERSION, 'requested_ids': ids,
             'requested': [by_id[x]['path'] for x in requested],
             'selected': paths, 'selected_ids': loaded_ids,
             'reason': str(payload.get('reason', '')),
             'unavailable_requested': [], 'all_requested_ids_resolved': True,
             'snapshot_sha256': snapshot,
             'read_trace_policy': 'Every requested ID resolves exactly; any unknown selection rejects the entire attempt. Mandatory general cards are injected by code.',
             'loaded': [{'id': x, 'path': by_id[x]['path'], 'sha256': by_id[x]['sha256']} for x in loaded_ids]}
    return {path: available[path] for path in paths}, trace
