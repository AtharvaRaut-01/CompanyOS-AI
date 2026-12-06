import importlib.util,pathlib,sys
p=pathlib.Path(__file__).with_name('run_regression.py')
s=importlib.util.spec_from_file_location('phase36_envelope',p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
m.OUT=m.OUT/'final-run';m.OUT.mkdir(exist_ok=False)
sys.exit(m.main())
