-- Listens for the panel bridge. LrSocket sockets are one-way, so there is one for
-- commands coming in and one for replies going out. See micropanel/lrlink.py.
local LrApplication = import 'LrApplication'
local LrApplicationView = import 'LrApplicationView'
local LrDevelopController = import 'LrDevelopController'
local LrDialogs = import 'LrDialogs'
local LrFunctionContext = import 'LrFunctionContext'
local LrPrefs = import 'LrPrefs'
local LrSocket = import 'LrSocket'
local LrTasks = import 'LrTasks'

local Actions = require 'Actions'
local Adjust = require 'Adjust'
local Bridge = require 'Bridge'

local PORT_IN, PORT_OUT = 37461, 37462

if MicroPanel then MicroPanel.running = false end -- replaced on plug-in reload
local state = { running = true, connected = false }
MicroPanel = state

local logger = import 'LrLogger'( 'MicroPanel' )
logger:enable( 'logfile' )

local function reply( text )
  if state.connected and state.sender then state.sender:send( text .. '\n' ) end
end

local function report( where, err )
  err = tostring( err ):gsub( '[\r\n]+', ' ' )
  logger:warn( where .. ': ' .. err )
  reply( 'err ' .. where .. ': ' .. err )
end

local function try( where, func, ... )
  local ok, result = LrTasks.pcall( func, ... )
  if ok then return result end
  report( where, result )
end

local function ready()
  return LrApplicationView.getCurrentModuleName() == 'develop'
    and LrApplication.activeCatalog():getTargetPhoto() ~= nil
end

local HANDLERS = {
  hello = function()
    state.greet = true -- answered by the main loop once the reply socket is up
  end,
  adj = function( rest )
    local seq, batch = rest:match( '^(%d+)%s*(.*)$' )
    if not seq then return end
    local values = ready() and try( 'adjust', Adjust.batch, batch ) or ''
    reply( 'ack ' .. seq .. ' ' .. values ) -- always, or the bridge waits for its timeout
  end,
  reset = function( rest )
    if not ready() then return end
    local out = {}
    for id in rest:gmatch( '%S+' ) do
      local v = try( 'reset ' .. id, Adjust.reset, id )
      if v then out[ #out + 1 ] = string.format( '%s=%.4g', id, v ) end
    end
    reply( 'values ' .. table.concat( out, ' ' ) )
  end,
  act = function( rest )
    local action = Actions.table[ rest ]
    if not action then return report( 'action', 'unknown ' .. rest ) end
    LrTasks.startAsyncTask( function() try( rest, action ) end )
  end,
  preset = function( rest )
    LrTasks.startAsyncTask( function() try( 'preset', Actions.applyPreset, rest ) end )
  end,
  bezel = function( rest ) LrDialogs.showBezel( rest, #rest > 24 and 3 or 0.8 ) end,
  panel = function( rest ) state.panel = rest end, -- shown in the Plug-in Manager
  reveal = function( rest ) state.reveal = rest == '1' state.configured = false end,
}

local function onMessage( _, message )
  if type( message ) ~= 'string' then return end
  for line in message:gmatch( '[^\r\n]+' ) do
    local verb, rest = line:match( '^(%S+)%s*(.-)%s*$' )
    local handler = verb and HANDLERS[ verb ]
    if handler then try( verb, handler, rest ) end
  end
end

-- Closing a socket ourselves also ends in onClosed, some time later. Callbacks of
-- sockets that were already replaced must not drop the new ones.
local generation = 0

local function bindReceiver( context )
  local mine = generation
  state.receiver = LrSocket.bind {
    functionContext = context,
    plugin = _PLUGIN,
    port = PORT_IN,
    mode = 'receive',
    onMessage = onMessage,
    onClosed = function()
      if mine == generation then state.dropped = true end
    end,
    onError = function( socket, err )
      if mine == generation and state.running and err == 'timeout' then socket:reconnect() end
    end,
  }
end

local function bindSender( context )
  local mine = generation
  state.sender = LrSocket.bind {
    functionContext = context,
    plugin = _PLUGIN,
    port = PORT_OUT,
    mode = 'send',
    onConnected = function()
      if mine == generation then state.connected = true end
    end,
    onClosed = function()
      if mine == generation then state.connected = false state.dropped = true end
    end,
    onError = function( socket, err )
      if mine ~= generation then return end
      state.connected = false
      if state.running and err == 'timeout' then socket:reconnect() end
    end,
  }
end

LrTasks.startAsyncTask( function()
  LrFunctionContext.callWithContext( 'MicroPanel sockets', function( context )
    bindReceiver( context )
    bindSender( context )

    local prefs = LrPrefs.prefsForPlugin()
    if prefs.autoStart ~= false then
      LrTasks.sleep( 2 ) -- an already running bridge reconnects within a second
      if state.running and not state.connected then Bridge.start( true ) end
    end

    local module
    while state.running do
      if state.dropped then
        -- The bridge went away: replace both sockets rather than reconnecting,
        -- so neither side is left half open.
        state.connected, state.dropped, state.greet, module = false, false, false, nil
        state.panel = nil
        generation = generation + 1
        state.receiver:close()
        state.sender:close()
        LrTasks.sleep( 0.2 )
        if not state.running then break end
        bindReceiver( context )
        bindSender( context )
      elseif state.connected then
        if state.greet then
          state.greet = false
          reply( 'hello ' .. LrApplication.versionString() )
          module = nil
        end
        local now = LrApplicationView.getCurrentModuleName()
        if now ~= module then
          module = now
          reply( 'module ' .. tostring( now ) )
        end
        if now == 'develop' and not state.configured then
          state.configured = true
          try( 'setup', function()
            -- Keep a turn of a knob to a single history step.
            LrDevelopController.setTrackingDelay( 1 )
            LrDevelopController.setMultipleAdjustmentThreshold( 0.6 )
            LrDevelopController.revealAdjustedControls( state.reveal == true )
          end )
        end
      end
      LrTasks.sleep( 0.25 )
    end
  end )
end )
