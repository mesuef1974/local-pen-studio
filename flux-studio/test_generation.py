import base64
import io
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
import engine_pipe
import generation


def image():
    buffer = io.BytesIO()
    Image.new('RGB', (80, 120), 'white').save(buffer, 'PNG')
    return 'data:image/png;base64,' + base64.b64encode(buffer.getvalue()).decode()


class FluxTests(unittest.TestCase):
    def test_presets_generate_instructions_without_style_filters(self):
        for style in generation.STYLES:
            data = generation.validate({'image': image(), 'style': style, 'prompt': 'Use a white background.'})
            prompt = generation.prompts(data)
            self.assertIn('white background', prompt)
            self.assertIn('Preserve facial identity only when a face is present there', prompt)
            self.assertIn('Retain only clothing or accessories visible in the main reference', prompt)
        source = Path('generation_service.py').read_text()
        self.assertNotIn('import cv2', source)
        self.assertNotIn('StableDiffusion', source)
        self.assertIn('num_inference_steps=4, guidance_scale=1.0', source)

    def test_reject_inactive_legacy_controls(self):
        for key, value in [('strength', .5), ('preserveSource', True), ('negativePrompt', 'text'), ('steps', 30)]:
            with self.assertRaises(ValueError):
                generation.validate({'image': image(), key: value})

    def test_input_boundaries(self):
        for extra in [{'seed': True}, {'seed': -1}, {'resolution': 769}, {'resolution': True},
                      {'style': 'other'}, {'prompt': 'x' * 1201}, {'style': 'custom'}, {'image': 'bad'}]:
            with self.assertRaises(ValueError):
                generation.validate({'image': image()} | extra)

    def test_text_only_does_not_condition_on_loaded_image_or_preservation(self):
        with self.assertRaisesRegex(ValueError, 'subject'):
            generation.validate({'mode': 'generate', 'style': 'generate-lines'})
        settings = generation.validate({'mode': 'generate', 'style': 'generate-lines', 'image': image(),
                                        'prompt': 'A black pen outline of a sailing boat.'})
        self.assertIsNone(settings['image'])
        self.assertNotIn("subject's identity", generation.prompts(settings))
        self.assertEqual(generation.dimensions(settings | {'aspect': 'wide', 'resolution': 512}), (512, 288))

    def test_multi_reference_requires_roles_and_rejects_wrong_modes(self):
        settings = generation.validate({'image': image(), 'mode': 'multi', 'references': [{'image': image(), 'role': 'style'}]})
        self.assertIn('Reference image 2:', generation.prompts(settings))
        for bad in [{'mode': 'multi'}, {'references': [{'image': image(), 'role': 'style'}]},
                    {'mode': 'multi', 'references': [{'image': image(), 'role': 'unknown'}]},
                    {'mode': 'multi', 'references': [{'image': image(), 'role': 'style'}] * 3},
                    {'mode': 'generate', 'references': [{'image': image(), 'role': 'style'}]}]:
            with self.assertRaises(ValueError):generation.validate({'image': image()} | bad)

    def test_control_and_preservation_rules_actually_change_instruction(self):
        settings = generation.validate({'image': image(), 'controls': {'detail': 'low', 'shading': 'none'}, 'preserve': {'pose': False}})
        prompt = generation.prompts(settings)
        self.assertIn('omit small textures', prompt)
        self.assertIn('no tonal fills', prompt)
        self.assertNotIn("Keep the main reference's pose", prompt)
        self.assertIn('Preserve facial identity only when a face is present there', prompt)
        for bad in [{'controls': {'detail': 'fake'}}, {'controls': {'strength': 99}}, {'preserve': {'pose': 1}}, {'aspect': '../x'}]:
            with self.assertRaises(ValueError):generation.validate({'image': image()} | bad)

    def test_catalog_is_complete_and_presets_fit_editable_field(self):
        self.assertEqual(len(generation.PRESETS), 24)
        self.assertEqual(len(generation.STYLES), 24)
        for preset in generation.PRESETS.values():
            self.assertLessEqual(len(preset['prompt']), 1200)
            self.assertIn(preset['mode'], ('edit', 'multi', 'generate'))

    def test_output_dimensions_keep_ratios_without_cropping_references(self):
        settings = generation.validate({'image': image(), 'resolution': 512})
        self.assertEqual(generation.dimensions(settings, (480, 640)), (384, 512))
        self.assertEqual(generation.dimensions(settings | {'aspect': 'square'}, (480, 640)), (512, 512))
        self.assertEqual(generation.dimensions(settings | {'aspect': 'landscape'}), (512, 352))

    def test_prompt_budget_counts_token_ids_not_encoding_dictionary_keys(self):
        from generation_service import prompt_token_count
        class Tokenizer:
            def apply_chat_template(self, messages, tokenize, **kwargs):
                if tokenize:return {'input_ids': list(range(513)), 'attention_mask': [1] * 513}
                return 'formatted chat instruction'
            def __call__(self, text, **kwargs):
                return {'input_ids': list(range(513)), 'attention_mask': [1] * 513}
        self.assertEqual(prompt_token_count(Tokenizer(), 'instruction'), 513)

    def test_manifest_file_sizes_are_required(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            manifest = {'model': generation.MODEL_ID, 'revision': generation.REVISION,
                        'files': {generation.QUANT_FILE: {'bytes': 4}}}
            (root / 'verified.json').write_text(json.dumps(manifest))
            with patch('generation.MODEL_DIR', root), patch('generation.PYTHON', Path(__file__)):
                self.assertFalse(generation.availability()[0])
                (root / generation.QUANT_FILE).write_bytes(b'1234')
                self.assertTrue(generation.availability()[0])

    def test_status_reports_readiness_and_local_work_only(self):
        gate = threading.Lock()
        with patch('generation.availability', return_value=(True, 'ready')):
            self.assertEqual(generation.status(gate), {'available': True, 'reason': 'ready', 'processing': False,
                                                       'model': 'FLUX.2 Klein 4B Q5_K_M'})
            with gate:
                self.assertTrue(generation.status(gate)['processing'])

    def test_service_noise_on_stdout_is_not_read_as_a_reply(self):
        class Service:
            stdout = io.StringIO('\n'.join(['library banner, not JSON', '[1, 2]',
                                            json.dumps({'state': 'running', 'step': 2, 'total': 4}),
                                            json.dumps({'result': {'image': 'x'}}), json.dumps({'done': True}), '']))
        events = []
        self.assertEqual(engine_pipe.read_reply(Service(), events.append), ({'image': 'x'}, None, True))
        self.assertEqual(events, [{'state': 'running', 'step': 2, 'total': 4}])

    def test_only_png_jpeg_webp_content_is_decoded(self):
        buffer = io.BytesIO()
        Image.new('RGB', (8, 8), 'white').save(buffer, 'BMP')
        with self.assertRaises(ValueError):
            generation.image_bytes('data:image/png;base64,' + base64.b64encode(buffer.getvalue()).decode())
        self.assertTrue(generation.image_bytes(image()))

    def live_worker(self, events):
        """A worker that stays alive until its stdin closes, answering from a scripted event list."""
        class Pipe:
            def __init__(self):
                self.lines = []
                self.closed = False
            def write(self, text):
                self.lines.append(text)
            def flush(self):
                pass
            def close(self):
                self.closed = True
        class Output:
            def readline(self):
                return events.pop(0) if events else ''
            def close(self):
                pass
        class Worker:
            def __init__(self):
                self.stdin = Pipe()
                self.stdout = Output()
            def poll(self):
                return 0 if self.stdin.closed else None
            def wait(self, timeout=None):
                return 0
        return Worker()

    def test_worker_loop_survives_rejected_requests_and_stops_on_fatal_errors(self):
        import generation_service

        class Engine:
            def generate(self, data):
                if data.get('bad'):
                    raise ValueError('طلب مرفوض')
                if data.get('crash'):
                    raise RuntimeError('CUDA out of memory')
                return {'seed': data['seed']}
        events = []
        lines = ['\n', json.dumps({'seed': 1}) + '\n', json.dumps({'bad': True}) + '\n', 'not json\n',
                 json.dumps({'seed': 2}) + '\n', json.dumps({'crash': True}) + '\n', json.dumps({'seed': 3}) + '\n']
        with patch('generation_service.emit', side_effect=events.append), patch('sys.stderr', io.StringIO()):
            self.assertEqual(generation_service.serve(lines, Engine()), 1)
        self.assertEqual([event['result']['seed'] for event in events if 'result' in event], [1, 2])
        self.assertEqual(sum(1 for event in events if event.get('done')), 5)
        self.assertEqual(events[2], {'error': 'طلب مرفوض'})
        self.assertNotIn('CUDA', json.dumps(events))
        with patch('generation_service.emit', side_effect=events.append):
            self.assertEqual(generation_service.serve([], Engine()), 0)

    def test_corrupt_download_is_set_aside_for_the_next_run(self):
        import hashlib
        import setup_flux
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'weights.bin'
            target.write_bytes(b'abc')
            good = hashlib.sha256(b'abc').hexdigest()
            self.assertEqual(setup_flux.verify(target, 3, good), good)
            with self.assertRaises(RuntimeError):
                setup_flux.verify(target, 3, '0' * 64)
            self.assertFalse(target.exists())
            self.assertEqual(len(list(Path(folder).glob('weights.bin.corrupt-*'))), 1)

    def test_interrupted_manifest_write_keeps_the_previous_one(self):
        import setup_flux
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'verified.json'
            setup_flux.write_atomic(target, 'old')
            with patch.object(Path, 'replace', side_effect=OSError), self.assertRaises(OSError):
                setup_flux.write_atomic(target, 'new')
            self.assertEqual(target.read_text(encoding='utf-8'), 'old')
            setup_flux.write_atomic(target, 'new')
            self.assertEqual(target.read_text(encoding='utf-8'), 'new')
            self.assertEqual([path.name for path in Path(folder).iterdir()], ['verified.json'])

    def test_worker_stops_a_cancelled_job_at_a_checkpoint_and_serves_the_next(self):
        import generation_service

        with tempfile.TemporaryDirectory() as folder:
            flag = Path(folder) / 'cancel.txt'

            class Engine(generation_service.Engine):
                def generate(self, data):
                    self.checkpoint()  # a stale or foreign id never stops this job
                    if data.get('wait'):
                        flag.write_text(self.job_id, encoding='utf-8')
                    self.checkpoint()
                    return {'seed': data['seed'], 'job': self.job_id}
            events = []
            flag.write_text('someone-else', encoding='utf-8')
            lines = [json.dumps({'seed': 1, 'wait': True, 'jobId': 'a'}) + '\n', json.dumps({'seed': 2, 'jobId': 'b'}) + '\n',
                     json.dumps({'seed': 3}) + '\n']
            with patch.dict('os.environ', {'FLUX_CANCEL_FILE': str(flag)}), patch('generation_service.emit', side_effect=events.append):
                self.assertEqual(generation_service.serve(lines, Engine()), 0)
            self.assertEqual(events[:4], [{'cancelled': True}, {'done': True}, {'result': {'seed': 2, 'job': 'b'}}, {'done': True}])
            self.assertEqual(events[4], {'result': {'seed': 3, 'job': None}})  # a job without an id is never cancelled

    def test_worker_ends_when_it_cannot_see_the_card_but_reports_the_reason(self):
        import generation_service

        class Engine:
            def generate(self, data):
                raise generation_service.CudaUnavailable('كرت NVIDIA غير ظاهر للنظام الآن')
        events = []
        lines = [json.dumps({'seed': 1}) + '\n', json.dumps({'seed': 2}) + '\n']
        with patch('generation_service.emit', side_effect=events.append):
            self.assertEqual(generation_service.serve(lines, Engine()), 1)
        self.assertEqual(events, [{'error': 'كرت NVIDIA غير ظاهر للنظام الآن'}, {'done': True, 'exiting': True}])

    def test_keep_warm_setting_is_bounded(self):
        for raw, expected in (('0', 0.0), ('45', 45.0), ('-1', 300.0), ('99999', 300.0), ('abc', 300.0), ('nan', 300.0)):
            with patch.dict('os.environ', {'FLUX_KEEP_WARM_S': raw}):
                self.assertEqual(engine_pipe.keep_warm_seconds(), expected)



class DependencyLockTests(unittest.TestCase):
    def test_server_requirements_pin_every_package_once(self):
        text = (Path(__file__).resolve().parent / 'requirements-server.txt').read_text(encoding='utf-8')
        lines = [line.strip() for line in text.splitlines() if line.strip() and not line.startswith('#')]
        self.assertTrue(all(line.count('==') == 1 for line in lines), lines)
        names = [line.split('==')[0].lower() for line in lines]
        self.assertEqual(len(names), len(set(names)))
        self.assertLessEqual({'cairosvg', 'numpy', 'opencv-contrib-python', 'pillow', 'pycairo', 'requests'}, set(names))

    def test_server_lock_matches_the_requirements_with_hashes(self):
        root = Path(__file__).resolve().parent
        def pins(filename):
            lines = (root / filename).read_text(encoding='utf-8').splitlines()
            return {line.split()[0] for line in lines if '==' in line and not line.startswith('#')}
        self.assertEqual(pins('requirements-server.lock'), pins('requirements-server.txt'))
        lock = (root / 'requirements-server.lock').read_text(encoding='utf-8')
        self.assertEqual(lock.count('--hash=sha256:'), len(pins('requirements-server.txt')))

    def test_lock_pins_every_direct_requirement_with_hashes(self):
        import re
        root = Path(__file__).resolve().parent
        lock = (root / 'requirements-flux.lock').read_text(encoding='utf-8')
        lines = lock.splitlines()
        starts = [index for index, line in enumerate(lines) if re.match(r'[A-Za-z0-9_.-]+==', line)]
        entries = ['\n'.join(lines[a:b]) for a, b in zip(starts, starts[1:] + [len(lines)])]
        pins = {}
        for entry in entries:
            name, version = entry.split(' ', 1)[0].split('==')
            self.assertIn('--hash=sha256:', entry, name)
            pins[re.sub(r'[-_.]+', '-', name).lower()] = version
        def pinned(filename):
            text = (root / filename).read_text(encoding='utf-8')
            return [line.strip() for line in text.splitlines() if line.strip() and not line.lstrip().startswith(('#', '-r'))]
        direct = pinned('requirements-flux.txt') + pinned('requirements-flux.in')
        self.assertTrue(any(line.startswith('torch==') for line in pinned('requirements-flux.txt')), 'Dependabot reads torch here')
        self.assertTrue(any(line.startswith('torch==') and '+' in line for line in pinned('requirements-flux.in')), 'CUDA build of torch')
        for line in direct:
            name, version = line.split('==')
            locked = pins.get(name.lower())
            # PEP 440: a pin without a local label (2.14.1) matches the locked local build (2.14.1+cu130).
            self.assertEqual(locked if '+' in version else (locked or '').split('+')[0], version, line)

if __name__ == '__main__':
    unittest.main()
