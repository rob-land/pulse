desktop_file = configure_file(
  input: 'land.rob.Pulse.desktop.in',
  output: 'land.rob.Pulse.desktop',
  copy: true,
  install: true,
  install_dir: get_option('datadir') / 'applications',
)

configure_file(
  input: 'land.rob.Pulse.metainfo.xml.in',
  output: 'land.rob.Pulse.metainfo.xml',
  copy: true,
  install: true,
  install_dir: get_option('datadir') / 'metainfo',
)

install_data('land.rob.Pulse.gschema.xml',
  install_dir: get_option('datadir') / 'glib-2.0' / 'schemas',
)
