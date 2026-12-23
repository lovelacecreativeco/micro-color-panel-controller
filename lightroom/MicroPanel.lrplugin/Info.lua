return {
  LrSdkVersion = 13.0,
  LrSdkMinimumVersion = 11.0, -- masks and color grading functions
  LrToolkitIdentifier = 'com.micropanel.lightroom',
  LrPluginName = 'Micro Color Panel',
  LrInitPlugin = 'Init.lua',
  LrForceInitPlugin = true,
  LrShutdownPlugin = 'Shutdown.lua',
  LrDisablePlugin = 'Shutdown.lua',
  LrEnablePlugin = 'Init.lua',
  LrPluginInfoProvider = 'PluginInfo.lua',
  LrExportMenuItems = {
    { title = 'Edit panel &layout...', file = 'OpenEditor.lua' },
    { title = '&Start panel bridge', file = 'StartBridge.lua' },
    { title = 'S&top panel bridge', file = 'StopBridge.lua' },
  },
  VERSION = { major = 0, minor = 1, revision = 0 },
}
