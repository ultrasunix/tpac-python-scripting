import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
import numpy as np
import matplotlib.pyplot as plt
import main_experiment as main
from hardware_profile import PROFILE
from experiment_validation import acquisition_settings, validate_imaging
from fn_experiment import run_experiment


def settings(**changes):
    d = vars(main).copy()
    d.update(changes)
    return SimpleNamespace(**d)


class ValidationTests(unittest.TestCase):
    def test_default_prf(self):
        e = acquisition_settings(settings())
        self.assertEqual(e.SLOT_US, 10000)
        self.assertEqual(e.SAMPLE_HZ, 50e6)
        self.assertEqual(e.REPORTED_VOLTAGE_V, 100)

    def test_prf_only_one_user_input(self):
        e = acquisition_settings(settings(prf=50))
        self.assertEqual(e.SLOT_US, 20000)
        for key in ('approved_prf_hz', 'approved_max_v', 'probe_approved', 'mapping_verified'):
            self.assertFalse(hasattr(main,key))

    def test_outside_bounds(self):
        for changes in ({'prf':101}, {'prf':0}, {'db_gain':40}, {'sample_freq':75e6},
                        {'no_elements':65}, {'no_elements':3.5}, {'range_us':50.001},
                        {'pulse_width_ns':90}, {'averages':0}, {'prf':float('nan')}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                acquisition_settings(settings(**changes))

    def test_no_arbitrary_average_ceiling(self):
        self.assertEqual(acquisition_settings(settings(averages=1000)).FMC_REPEATS,1000)

    def test_active_requires_profile_confirmation(self):
        with self.assertRaises(ValueError):
            acquisition_settings(settings(mode='acquire'))
        confirmed=replace(PROFILE,operating_envelope_confirmed=True,physical_mapping_confirmed=True)
        self.assertEqual(acquisition_settings(settings(mode='acquire'),confirmed).SLOT_US,10000)

    def test_unsupported_voltage_is_not_programmed(self):
        with self.assertRaises(ValueError):
            acquisition_settings(settings(),replace(PROFILE,voltage_v=80))

    def test_imaging_inputs(self):
        validate_imaging(settings(pixel_size=.1),50e6)
        for changes in ({'pixel_size':0}, {'angle_limit':91}, {'pass_filter_range':(2.5e6,25e6)},
                        {'db_range':-40}, {'blank_us':-1}, {'x_offset':float('inf')}):
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                validate_imaging(settings(**changes),50e6)

    def test_configure_dispatch(self):
        with patch('fn_experiment.subprocess.run') as compile_mock, patch('main_fmc.main',return_value=0) as capture:
            run_experiment(settings(mode='configure',compile_bridge=True,prf=100))
            compile_mock.assert_called_once()
            args,e,_=capture.call_args.args
            self.assertIn('--configure',args)
            self.assertNotIn('--active',args)
            self.assertEqual(e.SLOT_US,10000)

    def test_active_dispatch_profile_ceiling(self):
        confirmed=replace(PROFILE,operating_envelope_confirmed=True,physical_mapping_confirmed=True)
        with patch('fn_experiment.subprocess.run'), patch('main_fmc.main',return_value=1) as capture:
            with self.assertRaises(RuntimeError):
                run_experiment(settings(mode='acquire',prf=50,compile_bridge=True),confirmed)
            args,e,_=capture.call_args.args
            self.assertIn('--active',args)
            self.assertIn('--upload',args)
            self.assertEqual(e.SLOT_US,20000)
            self.assertEqual(float(args[args.index('--approved-prf-hz')+1]),100)

    def test_offline_dispatch_no_hardware(self):
        with TemporaryDirectory() as td:
            f=Path(td)/'fmc.npz'
            np.savez(f,rf=np.zeros((3,3,501),np.int8),time_s=np.arange(501)/50e6,sample_hz=50e6,mapping_verified=True,passed=True)
            with patch('fn_experiment.subprocess.run') as compile_mock, patch('main_fmc.main') as capture, patch('matplotlib.pyplot.show'):
                run_experiment(settings(mode='offline',offline_file=f,x_size=2,z_size=2,pixel_size=.5,save_image=True))
                compile_mock.assert_not_called()
                capture.assert_not_called()
                self.assertEqual(len(list(Path(td).glob('tfm_script_*.mat'))),1)
                plt.close("all")

if __name__=='__main__': unittest.main()
