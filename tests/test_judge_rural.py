"""Verify blind mapping and evidence validation without API calls."""
import importlib.util
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
spec = importlib.util.spec_from_file_location('judge_rural', ROOT / 'scripts/judge_rural_first10.py')
judge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(judge)


def result(winner, a=4, b=2):
    return {'winner': winner, 'reason': '判断理由',
            'scores': {label:{m: value for m in judge.METRICS} for label,value in [('A',a),('B',b)]},
            'evidence': {label:[{'quote':'原文一','reason':'说明'}, {'quote':'原文二','reason':'说明'}] for label in ('A','B')}}


class JudgeTests(unittest.TestCase):
    def test_missing_evidence_bracket_preserves_all_content(self):
        expected=result('A')
        text=json.dumps({k:expected[k] for k in ('scores','evidence','winner','reason')}, ensure_ascii=False)
        # The last evidence list lacks its closing bracket before evidence's }.
        broken=text.replace('}]}, "', '}}, "', 1)
        self.assertNotEqual(text,broken)
        self.assertEqual(judge.parse_judgment(broken),expected)

    def test_missing_comma_is_not_silently_rewritten(self):
        text=json.dumps(result('A'))
        broken=text.replace('"winner": "A",', '"winner": "A"', 1)
        with self.assertRaises(json.JSONDecodeError):judge.parse_judgment(broken)

    def test_swapped_orders_map_back_to_same_arm(self):
        key = {'作品/ep01': {'A':'trained','B':'empty'}}
        records = [{'pair':'作品/ep01', 'order':'AB', 'result':result('A')},
                   {'pair':'作品/ep01', 'order':'BA', 'result':result('B',2,4)}]
        data=judge.summarize(records,key)
        self.assertEqual(data['episodes'][0]['winner'],'trained')
        self.assertEqual(data['summary']['all']['trained_minus_empty']['overall'],2)
        self.assertEqual(data['summary']['all']['pairs'],1)

    def test_position_preference_is_not_counted_as_a_win(self):
        key = {'作品/ep01': {'A':'trained','B':'empty'}}
        records = [{'pair':'作品/ep01','order':order,'result':result('A')} for order in ('AB','BA')]
        data=judge.summarize(records,key)
        self.assertEqual(data['episodes'][0]['winner'],'order_sensitive')
        self.assertEqual(data['summary']['all']['trained_minus_empty']['overall'],0)

    def test_both_orders_required(self):
        with self.assertRaises(ValueError):
            judge.summarize([], {'作品/ep01': {'A':'trained','B':'empty'}})

    def test_fabricated_quote_and_out_of_range_score_rejected(self):
        texts = {'A':'原文一 原文二','B':'原文一 原文二'}
        judge.validate(result('tie'),texts)
        invalid=result('A');invalid['evidence']['A'][0]['quote']='编造内容'
        with self.assertRaises(ValueError):judge.validate(invalid,texts)
        for value in [0,6,True,3.5]:
            invalid=result('A');invalid['scores']['A']['overall']=value
            with self.assertRaises(ValueError):judge.validate(invalid,texts)


if __name__ == '__main__':unittest.main()
