"""Synthetic test data only."""
import json
import tempfile
import unittest
from pathlib import Path
from S100Repair import run, header, field, u, q, baghead


def sample(topic):
    con = header(op=b'\7', conn=u(0), topic=topic) + field(header(topic=topic, type=b'std_msgs/String', md5sum=b'992ce8a1687cec8c8bd883ec73ca41d1', message_definition=b'string data\n'))
    records = [header(op=b'\2', conn=u(0), time=u(i)+u(0))+field(field(b'hello')) for i in (1, 2)]
    h = header(op=b'\3', index_pos=q(0), conn_count=u(0), chunk_count=u(0))
    return (b'#ROSBAG V2.0\n'+h+field(b' '*(4100-len(h)))+
            header(op=b'\5', compression=b'none', size=u(0))+u(0)+con+b''.join(records))


class Repair(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.src = self.root/'private_sample'
        (self.src/'info').mkdir(parents=True)
        self.main = self.src/'all_demo.bag.active'
        self.main.write_bytes(sample(b'/lidar_packets'))
        (self.src/'info/info_demo.bag.active').write_bytes(sample(b'/private_topic'))
        (self.src/'project_info.json').write_text(json.dumps(dict(device_model='S100', project_finished=False)))

    def repair(self):
        return run(self.src, self.root, log=lambda _: None)

    def test_success(self):
        original = self.main.read_bytes()
        out = self.repair()
        self.assertEqual(original, self.main.read_bytes())
        self.assertEqual(json.loads((out/'project_info.json').read_text())['work_duration'], 1)
        with (out/'all_demo.bag').open('rb') as stream:
            self.assertGreater(baghead(stream), 4117)
        report = (out.parent/'修复报告.txt').read_text(encoding='utf-8-sig')
        for value in ('private_sample', 'private_topic', 'all_demo', str(self.root)):
            self.assertNotIn(value, report)
        self.assertIsNone(run(out, self.root, log=lambda _: None))

    def test_s20(self):
        meta = self.src/'project_info.json'
        meta.write_text(json.dumps(dict(device_model='SHARE SLAM S20', project_finished=False, left_image_count=10)))
        self.main.write_bytes(sample(b'/livox/lidar'))
        out = self.repair()
        info = json.loads((out/'project_info.json').read_text())
        self.assertEqual(info['device_model'], 'SHARE SLAM S20')
        self.assertTrue(info['project_finished'])
        self.assertEqual(info['left_image_count'], 10)
        self.assertNotIn('navi_image_count', info)

    def test_without_model(self):
        (self.src/'project_info.json').write_text(json.dumps(dict(project_finished=False)))
        self.assertTrue(self.repair().is_dir())

    def test_unrecognized_topic(self):
        self.main.write_bytes(sample(b'/unknown'))
        with self.assertRaisesRegex(ValueError, '雷达'):
            self.repair()
        self.assertFalse(list(self.root.glob('Scan_*/private_sample')))

    def test_compression(self):
        self.main.write_bytes(sample(b'/livox/lidar').replace(b'compression=none', b'compression=bz2x'))
        with self.assertRaisesRegex(ValueError, '压缩'):
            run(self.src, log=lambda _: None)

    def test_tail(self):
        self.main.write_bytes(self.main.read_bytes()[:-2])
        out = self.repair()
        self.assertEqual(json.loads((out/'project_info.json').read_text())['work_duration'], 0)

    def test_duplicate(self):
        self.main.with_suffix('').touch()
        with self.assertRaises(ValueError):
            self.repair()

    def test_nested_output(self):
        with self.assertRaises(ValueError):
            run(self.src, self.src, log=lambda _: None)


if __name__ == '__main__':
    unittest.main()
