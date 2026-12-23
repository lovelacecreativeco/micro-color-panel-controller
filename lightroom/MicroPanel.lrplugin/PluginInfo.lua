local LrPrefs = import 'LrPrefs'
local LrTasks = import 'LrTasks'
local LrView = import 'LrView'
local Bridge = require 'Bridge'

local open = false

local function status()
  if MicroPanel and MicroPanel.connected then
    return 'Bridge: running in the background, without a window.\nPanel: '
      .. ( MicroPanel.panel or 'waiting for the bridge' )
  end
  return 'Bridge: not running. Click Start bridge.\n'
end

return {
  startDialog = function( props )
    open = true
    props.status = status()
    LrTasks.startAsyncTask( function()
      while open do
        props.status = status()
        LrTasks.sleep( 0.5 )
      end
    end )
  end,

  endDialog = function() open = false end,

  sectionsForTopOfDialog = function( f, props )
    local prefs = LrPrefs.prefsForPlugin()
    if prefs.autoStart == nil then prefs.autoStart = true end
    return { {
      title = 'DaVinci Resolve Micro Color Panel',
      bind_to_object = prefs,
      f:static_text {
        title = LrView.bind { key = 'status', bind_to_object = props },
        fill_horizontal = 1,
        height_in_lines = 2,
      },
      f:checkbox {
        title = 'Start the panel bridge with Lightroom',
        value = LrView.bind 'autoStart',
      },
      f:row {
        f:push_button {
          title = 'Start bridge',
          action = function() LrTasks.startAsyncTask( function() Bridge.start( false ) end ) end,
        },
        f:push_button {
          title = 'Stop bridge',
          action = function() LrTasks.startAsyncTask( Bridge.stop ) end,
        },
        f:push_button {
          title = 'Edit panel layout...',
          action = function() LrTasks.startAsyncTask( Bridge.openEditor ) end,
        },
      },
    } }
  end,
}
