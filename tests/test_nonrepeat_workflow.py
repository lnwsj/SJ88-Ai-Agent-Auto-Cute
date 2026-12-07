"""Safety and non-overlap regression tests for the nonrepeat workflow."""
import argparse
import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock


SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'nonrepeat_workflow.py'
spec = importlib.util.spec_from_file_location('nonrepeat_workflow', SCRIPT)
workflow = importlib.util.module_from_spec(spec)
spec.loader.exec_module(workflow)


def sample_plan(root):
    root = Path(root)
    source = str(root / 'source.mp4')
    return {
        'work': str(root), 'fps': 30, 'guard_seconds': .2,
        'clips': 2, 'shots_per_clip': 1,
        'sources': [{'path': source, 'name': 'source.mp4', 'sha256': '0' * 64, 'duration': 20}],
        'pieces': [
            {'id': 'c001_s001', 'clip': 1, 'shot': 1, 'source': 'source.mp4', 'source_path': source, 'start': .5, 'end': 1.5, 'frames': 30, 'duration': 1},
            {'id': 'c002_s001', 'clip': 2, 'shot': 1, 'source': 'source.mp4', 'source_path': source, 'start': 1.7, 'end': 2.7, 'frames': 30, 'duration': 1},
        ],
    }


class PlanSafetyTests(unittest.TestCase):
    def test_valid_nonoverlapping_plan_is_accepted(self):
        with tempfile.TemporaryDirectory() as d:
            workflow.verify_plan(sample_plan(d))

    def test_plan_rejects_hidden_frame_overlap(self):
        with tempfile.TemporaryDirectory() as d:
            plan = sample_plan(d)
            # Each encoded piece is one second, despite this short declared interval.
            plan['pieces'][0]['end'] = 1.0
            plan['pieces'][1]['start'] = 1.2
            plan['pieces'][1]['end'] = 1.7
            with self.assertRaises(ValueError):
                workflow.verify_plan(plan)

    def test_plan_rejects_unregistered_source(self):
        with tempfile.TemporaryDirectory() as d:
            plan = sample_plan(d)
            plan['pieces'][0]['source_path'] = str(Path(d) / 'unregistered.mp4')
            with self.assertRaises(ValueError):
                workflow.verify_plan(plan)

    def test_plan_enforces_configured_guard(self):
        with tempfile.TemporaryDirectory() as d:
            plan = sample_plan(d)
            plan['guard_seconds'] = .5
            with self.assertRaises(ValueError):
                workflow.verify_plan(plan)

    def test_plan_rejects_path_traversal_piece_id(self):
        with tempfile.TemporaryDirectory() as d:
            plan = sample_plan(d)
            plan['pieces'][0]['id'] = '../../escaped'
            with self.assertRaises(ValueError):
                workflow.verify_plan(plan)

    def test_input_identical_files_are_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            sources = root / 'input'
            sources.mkdir()
            (sources / 'one.mp4').write_bytes(b'identical')
            (sources / 'two.mp4').write_bytes(b'identical')
            args = argparse.Namespace(input=sources, work=root/'work', clips=1, shots=1, fps=30,
                                      seconds=1, guard=.2, width=128, height=128, encoder='libx264', assets=None)
            info = {'streams': [{'codec_type': 'video'}], 'format': {'duration': '20'}}
            with mock.patch.object(workflow, 'probe', return_value=info):
                with self.assertRaisesRegex(ValueError, 'identical source'):
                    workflow.make_plan(args)
            self.assertFalse((root/'work'/'plan.json').exists())

    def test_audio_longer_than_montage_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            sources = root / 'input'
            sources.mkdir()
            (sources / 'one.mp4').write_bytes(b'source')
            for filename in ('cover.png', 'audio.wav', 'sub.ass'):
                (root / filename).write_bytes(filename.encode())
            manifest = root/'assets.json'
            manifest.write_text(json.dumps({'1': {'cover': 'cover.png', 'audio': 'audio.wav', 'subtitle_ass': 'sub.ass'}}), encoding='utf-8')
            args = argparse.Namespace(input=sources, work=root/'work', clips=1, shots=1, fps=30,
                                      seconds=1, guard=.2, width=128, height=128, encoder='libx264', assets=manifest)
            def fake_probe(path):
                return {'streams': [{'codec_type': 'audio' if str(path).endswith('.wav') else 'video'}],
                        'format': {'duration': '3' if str(path).endswith('.wav') else '20'}}
            with mock.patch.object(workflow, 'probe', side_effect=fake_probe):
                with self.assertRaisesRegex(ValueError, 'audio is longer'):
                    workflow.make_plan(args)
            self.assertFalse((root/'work'/'plan.json').exists())


class ResumeAndVerificationSafetyTests(unittest.TestCase):
    def test_run_refuses_changed_source_and_releases_lock(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            plan = sample_plan(root)
            plan['assets'] = None
            (root / 'source.mp4').write_bytes(b'changed')
            (root / 'plan.json').write_text(json.dumps(plan), encoding='utf-8')
            with self.assertRaises(ValueError):
                workflow.execute(argparse.Namespace(work=root))
            self.assertFalse((root / '.running.lock').exists())
            self.assertFalse((root / 'final').exists())

    def test_run_refuses_existing_lock_without_removing_it(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / 'plan.json').write_text(json.dumps(sample_plan(root)), encoding='utf-8')
            lock = root / '.running.lock'
            lock.write_text('other running process', encoding='utf-8')
            with self.assertRaises(RuntimeError):
                workflow.execute(argparse.Namespace(work=root))
            self.assertEqual(lock.read_text(encoding='utf-8'), 'other running process')

    def test_resume_rejects_complete_ledger_with_missing_pieces(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for name in ('ledger', 'tmp', 'final'):
                (root / name).mkdir()
            plan = sample_plan(root)
            output = root / 'final' / 'clip_001.mp4'
            output.write_bytes(b'not actually a valid video')
            record = {'status': 'complete', 'output_sha256': hashlib.sha256(output.read_bytes()).hexdigest(), 'pieces': []}
            (root / 'ledger' / 'clip_001.json').write_text(json.dumps(record), encoding='utf-8')
            with self.assertRaises((ValueError, RuntimeError)):
                workflow.process_clip(root, plan, 1)

    def test_verify_rejects_output_outside_final_directory(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / 'work'
            root.mkdir()
            for name in ('ledger', 'tmp', 'final'):
                (root / name).mkdir()
            plan = sample_plan(root)
            plan['clips'] = 1
            plan['pieces'] = plan['pieces'][:1]
            source = root / 'source.mp4'
            source.write_bytes(b'source')
            plan['sources'][0]['sha256'] = hashlib.sha256(source.read_bytes()).hexdigest()
            (root / 'plan.json').write_text(json.dumps(plan), encoding='utf-8')
            other = Path(d) / 'unrelated.mp4'
            other.write_bytes(b'not the delivered video')
            item = {'id': 'c001_s001', 'tmp_path': str(root / 'tmp' / 'c001_s001.mp4'), 'deleted': True}
            record = {'status': 'complete', 'output_path': str(other), 'output_sha256': hashlib.sha256(other.read_bytes()).hexdigest(), 'pieces': [item]}
            (root / 'ledger' / 'clip_001.json').write_text(json.dumps(record), encoding='utf-8')
            with self.assertRaises((ValueError, RuntimeError)):
                workflow.verify(argparse.Namespace(work=root))


if __name__ == '__main__':
    unittest.main()
