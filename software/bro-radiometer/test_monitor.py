import unittest
import numpy as np
import monitor as m

class SpectrumTests(unittest.TestCase):
    def test_tone(self):
        t = np.arange(m.BLOCK)
        z = 50 * np.exp(2j * np.pi * 37 * t / m.FFT)
        raw = np.column_stack((z.real + 127.5, z.imag + 127.5)).astype(np.uint8).tobytes()
        p, rails = m.spectra(raw)
        self.assertEqual(m.OFFSETS[p.mean(axis=0).argmax()], 37)
        self.assertEqual(rails, 0)
        self.assertEqual(p.shape, (256, 299))
    def test_clipping(self):
        _, rails = m.spectra(bytes(2*m.BLOCK))
        self.assertEqual(rails, 2*m.BLOCK)
    def test_short(self):
        with self.assertRaises(IOError):
            m.spectra(b'123')

if __name__ == '__main__':
    unittest.main()
