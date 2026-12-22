local Bridge = require 'Bridge'
import 'LrTasks'.startAsyncTask( function()
  if MicroPanel and MicroPanel.connected then
    import 'LrDialogs'.message( 'The panel bridge is already running.' )
  else
    Bridge.start( false )
  end
end )
