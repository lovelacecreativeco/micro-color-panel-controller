-- Minimal stand-in for the Lightroom SDK: enough to run the real plug-in files.
-- Like Lightroom, Develop functions raise outside the Develop module, integer
-- sliders are rounded, and sleeping is only allowed inside a task.
local tasks = {}
local clock = 0
FAKE = { module = 'develop', values = {}, ranges = {}, calls = {}, bezels = {}, photo = {}, errors = {}, masks = {} }

local function log( name, ... )
  local parts = { name }
  for i = 1, select( '#', ... ) do parts[ #parts + 1 ] = tostring( ( select( i, ... ) ) ) end
  FAKE.calls[ #FAKE.calls + 1 ] = table.concat( parts, ' ' )
end

local T = {}
function T.startAsyncTask( f ) tasks[ #tasks + 1 ] = { co = coroutine.create( f ), wake = 0 } end
function T.sleep( s ) coroutine.yield( s ) end
function T.pcall( f, ... )
  local co, args = coroutine.create( f ), { ... }
  while true do
    local r = { coroutine.resume( co, unpack( args ) ) }
    if not r[ 1 ] then return false, r[ 2 ] end
    if coroutine.status( co ) == 'dead' then return unpack( r ) end
    args = { coroutine.yield( r[ 2 ] ) }
  end
end
function FAKE.step( now )
  clock = now
  local current = tasks
  tasks = {}
  for _, t in ipairs( current ) do
    if t.wake <= now then
      local ok, s = coroutine.resume( t.co )
      if not ok then FAKE.errors[ #FAKE.errors + 1 ] = tostring( s ) end
      t.wake = now + ( tonumber( s ) or 0 )
    end
    if coroutine.status( t.co ) ~= 'dead' then tasks[ #tasks + 1 ] = t end
  end
end

local D = {}
local function develop() assert( FAKE.module == 'develop', 'must be called in Develop' ) end
function D.getRange( p ) develop() local r = assert( FAKE.ranges[ p ], 'unknown param ' .. p ) return r[ 1 ], r[ 2 ] end
function D.getValue( p ) develop() assert( FAKE.ranges[ p ], 'unknown param ' .. p ) return FAKE.values[ p ] end
function D.setValue( p, v )
  develop()
  local r = assert( FAKE.ranges[ p ], 'unknown param ' .. p )
  assert( v >= r[ 1 ] and v <= r[ 2 ], 'out of range ' .. p )
  FAKE.values[ p ] = p == 'Exposure' and v or math.floor( v + 0.5 )
  FAKE.sets = ( FAKE.sets or 0 ) + 1
end
function D.resetToDefault( p ) develop() assert( FAKE.ranges[ p ] ) FAKE.values[ p ] = 0 log( 'resetToDefault', p ) end
function D.getSelectedTool() develop() return FAKE.tool or 'loupe' end
function D.selectTool( t ) develop() FAKE.tool = t log( 'selectTool', t ) end
function D.goToMasking() develop() FAKE.tool = 'masking' end
function D.getAllMasks() develop() return FAKE.masks end
function D.getSelectedMask() develop() return FAKE.mask end
function D.selectMask( id ) develop() FAKE.mask = id log( 'selectMask', id ) end
for _, n in ipairs { 'setAutoTone', 'setAutoWhiteBalance', 'resetAllDevelopAdjustments', 'resetCrop', 'resetTransforms',
  'resetMasking', 'resetHealing', 'editInPhotoshop', 'showClipping', 'createNewMask', 'duplicateAndInvertMask',
  'deleteMask', 'toggleOverlay', 'setTrackingDelay', 'setMultipleAdjustmentThreshold', 'revealAdjustedControls',
  'goToHealing' } do
  D[ n ] = function( ... ) develop() log( n, ... ) end
end

local function recorder( prefix, extra )
  return setmetatable( extra or {}, { __index = function( _, n ) return function( ... ) log( prefix .. n, ... ) end end } )
end

FAKE.messages = {}
local photo = FAKE.photo
photo.settings = { Exposure = 1, CropTop = 0.2, MaskGroupBasedCorrections = {}, EnableSplitToning = true }
function photo:getDevelopSettings() return self.settings end
function photo:applyDevelopSettings( s ) assert( FAKE.writing, 'needs write access' ) FAKE.applied = s for k, v in pairs( s ) do self.settings[ k ] = v end end
function photo:createDevelopSnapshot( n ) assert( FAKE.writing ) log( 'snapshot' ) end
function photo:rotateLeft() assert( FAKE.writing ) log( 'rotateLeft' ) end
function photo:rotateRight() assert( FAKE.writing ) log( 'rotateRight' ) end
function photo:applyDevelopPreset( p ) assert( FAKE.writing ) log( 'preset', p:getName() ) end
local catalog = {}
function catalog:getTargetPhoto() return FAKE.photo end
function catalog:createVirtualCopies() log( 'createVirtualCopies' ) end
function catalog:withWriteAccessDo( _, f ) FAKE.writing = true f() FAKE.writing = false end
local preset = { getName = function() return 'My Film Look' end }

local modules = {
  LrTasks = T,
  LrDevelopController = D,
  LrApplication = {
    activeCatalog = function() return catalog end,
    versionString = function() return '16.1' end,
    developPresetFolders = function() return { { getDevelopPresets = function() return { preset } end } } end,
  },
  LrApplicationView = recorder( 'view.', {
    getCurrentModuleName = function() return FAKE.module end,
    switchToModule = function( m ) FAKE.module = m log( 'switchToModule', m ) end,
  } ),
  LrSelection = recorder( 'sel.' ),
  LrUndo = recorder( 'undo.', { canUndo = function() return true end, canRedo = function() return true end } ),
  LrDialogs = { showBezel = function( m ) FAKE.bezels[ #FAKE.bezels + 1 ] = m end, message = function( m ) FAKE.messages[ #FAKE.messages + 1 ] = m end },
  LrDate = { currentTime = function() return 0 end, timeToUserFormat = function() return 'now' end },
  LrFunctionContext = { callWithContext = function( _, f, ... ) return f( {}, ... ) end },
  LrPrefs = { prefsForPlugin = function() return { autoStart = false } end },
  LrLogger = function() return { enable = function() end, warn = function( _, m ) FAKE.errors[ #FAKE.errors + 1 ] = m end } end,
  LrSocket = { bind = function( params ) return PY_BIND( params ) end },
  LrFileUtils = {}, LrHttp = { post = function( ... ) return PY_POST( ... ) end }, LrPathUtils = {}, LrShell = {}, LrView = {},
}
function import( name ) return assert( modules[ name ], 'no fake for ' .. name ) end
_PLUGIN = { path = PLUGIN_PATH }
WIN_ENV = true
package.path = PLUGIN_PATH .. '/?.lua'
