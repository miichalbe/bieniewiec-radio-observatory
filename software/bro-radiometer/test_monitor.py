import unittest
import tempfile
from pathlib import Path
import numpy as np
import monitor as m

class SpectrumTests(unittest.TestCase):
    def test_grid(self):
        np.testing.assert_array_equal(m.FREQ, np.arange(49_400_000,49_700_000,1000))
        self.assertNotIn(0,m.OFFSETS)
    def test_tone(self):
        t = np.arange(m.BLOCK)
        z = 50 * np.exp(2j * np.pi * -300 * t / m.FFT)
        raw = np.column_stack((z.real + 127.5,z.imag + 127.5)).astype(np.uint8).tobytes()
        p, rails = m.spectra(raw)
        self.assertEqual(m.FREQ[p.mean(axis=0).argmax()],49_550_000)
        self.assertEqual(rails,0)
        self.assertEqual(p.shape,(256,300))
    def test_clipping(self):
        _, rails = m.spectra(bytes(2*m.BLOCK))
        self.assertEqual(rails,2*m.BLOCK)
    def test_short(self):
        with self.assertRaises(IOError): m.spectra(b'123')
    def test_statistics(self):
        a=m.Accumulator(); a.add(np.ones((2,300)),2); a.add(np.full((1,300),4.),3)
        mean,std,peak=np.split(a.values(),3)
        np.testing.assert_allclose(mean,2); np.testing.assert_allclose(std,np.sqrt(2)); np.testing.assert_allclose(peak,4)
        self.assertEqual((a.count,a.rails),(3,5))
    def test_queue(self):
        r=m.AsyncIQ(None); raw=bytearray(b'abc'); r.callback(raw); raw[0]=0
        self.assertEqual(r.queue.get_nowait()[0],b'abc')
        for _ in range(m.QUEUE_SIZE+2): r.callback(b'x')
        self.assertEqual(r.dropped,2)
        self.assertEqual(r.queue.qsize(),m.QUEUE_SIZE)
    def test_schema(self):
        with tempfile.TemporaryDirectory() as d:
            stamp=m.utc_now(); a=m.DailyCSV(Path(d),['a']); a.write(stamp,[1]); a.close()
            b=m.DailyCSV(Path(d),['b'])
            with self.assertRaises(RuntimeError): b.write(stamp,[2])

if __name__=='__main__': unittest.main()
