pkgdatadir = get_option('prefix') / get_option('datadir') / meson.project_name()
moduledir = pkgdatadir / 'pulse'

python = import('python')
conf = configuration_data()
conf.set('PYTHON', python.find_installation('python3').full_path())
conf.set('app_id', 'land.rob.Pulse')
conf.set('pkgdatadir', pkgdatadir)

configure_file(
  input: 'pulse.in',
  output: 'pulse',
  configuration: conf,
  install: true,
  install_dir: get_option('bindir'),
  install_mode: 'rwxr-xr-x',
)

install_data(
  ['__init__.py', 'main.py', 'window.py', 'edit_dialog.py',
   'monitor.py', 'store.py', 'secrets.py'],
  install_dir: moduledir,
)
