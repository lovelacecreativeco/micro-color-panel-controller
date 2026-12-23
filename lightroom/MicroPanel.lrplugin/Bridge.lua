-- Starting and stopping the bridge program, and opening its editor page.
local LrDialogs = import 'LrDialogs'
local LrFileUtils = import 'LrFileUtils'
local LrHttp = import 'LrHttp'
local LrPathUtils = import 'LrPathUtils'
local LrShell = import 'LrShell'

local Bridge = { URL = 'http://127.0.0.1:37463/' }

function Bridge.start( quiet )
  local folder = LrPathUtils.parent( _PLUGIN.path )
  local script = LrPathUtils.child( folder, WIN_ENV and 'start-bridge.cmd' or 'start-bridge.command' )
  if not LrFileUtils.exists( script ) then
    if not quiet then
      LrDialogs.message( 'Panel bridge not found',
        'Keep MicroPanel.lrplugin in the same folder as ' .. LrPathUtils.leafName( script )
          .. ', then add the plug-in again from there.', 'warning' )
    end
    return false
  end
  LrShell.openFilesInApp( { script }, WIN_ENV and 'explorer.exe' or '/usr/bin/open' )
  return true
end

-- Must run in a task. The bridge stays off until it is started again or Lightroom restarts.
function Bridge.stop()
  local _, info = LrHttp.post( Bridge.URL .. 'api/quit', '{}', {
    { field = 'Content-Type', value = 'application/json' },
    { field = 'X-Micro-Panel', value = '1' },
  }, 'POST', 5 )
  if type( info ) == 'table' and info.status == 200 then
    LrDialogs.showBezel( 'Panel bridge stopped', 2 )
    return true
  end
  if MicroPanel and MicroPanel.connected then
    LrDialogs.message( 'The panel bridge did not stop',
      'Try Settings > Stop the bridge in the layout editor.', 'warning' )
  else
    LrDialogs.message( 'The panel bridge is not running.' )
  end
  return false
end

function Bridge.openEditor()
  if not ( MicroPanel and MicroPanel.connected ) then
    if not Bridge.start( false ) then return end
    import 'LrTasks'.sleep( 2 )
  end
  LrHttp.openUrlInBrowser( Bridge.URL )
end

return Bridge
