"""Reuse the exact native DC36 eight-frame witness; change submission only."""
from unittest.mock import patch
from expanded_serial_wave import SerialWave32
from diagnose_native_dc36 import main
if __name__=='__main__':
    with patch('expanded_wave.Wave32',SerialWave32):main()
