-- Applies relative movement to Develop sliders through LrDevelopController.
local LrDevelopController = import 'LrDevelopController'

local Adjust = {}

-- Lightroom rounds what it stores, so tiny steps would vanish. For each value we
-- remember what we asked for and what Lightroom reported back; while the report is
-- unchanged, the next step continues from the precise value.
local shadow = {}
local wheelShadow = {}

local WHEELS = {
  shadow = { 'SplitToningShadowHue', 'SplitToningShadowSaturation' },
  midtone = { 'ColorGradeMidtoneHue', 'ColorGradeMidtoneSat' },
  highlight = { 'SplitToningHighlightHue', 'SplitToningHighlightSaturation' },
  global = { 'ColorGradeGlobalHue', 'ColorGradeGlobalSat' },
}

local function clamp( v, lo, hi )
  return math.max( lo, math.min( hi, v ) )
end

-- Raw files use Kelvin, which needs equal steps in ratio; rendered files use -100..100.
local function isKelvin( param, lo )
  return param == 'Temperature' and lo > 0
end

function Adjust.param( param, fraction )
  local current = LrDevelopController.getValue( param )
  local lo, hi = LrDevelopController.getRange( param )
  if type( current ) ~= 'number' or type( lo ) ~= 'number' or type( hi ) ~= 'number' then
    return nil -- not available for this photo or no mask selected
  end
  local s = shadow[ param ]
  local from = ( s and s.got == current ) and s.want or current
  local want
  if isKelvin( param, lo ) then
    want = from * ( hi / lo ) ^ fraction
  else
    want = from + fraction * ( hi - lo )
  end
  want = clamp( want, lo, hi )
  LrDevelopController.setValue( param, want )
  shadow[ param ] = { want = want, got = LrDevelopController.getValue( param ) }
  return want
end

-- Move the colour point on a grading wheel: hue is the angle, saturation the radius.
function Adjust.wheel( name, dx, dy )
  local ids = WHEELS[ name ]
  if not ids then return nil end
  local hue = LrDevelopController.getValue( ids[ 1 ] )
  local sat = LrDevelopController.getValue( ids[ 2 ] )
  if type( hue ) ~= 'number' or type( sat ) ~= 'number' then return nil end
  local s = wheelShadow[ name ]
  local x, y
  if s and s.hue == hue and s.sat == sat then
    x, y = s.x, s.y
  else
    x = sat / 100 * math.cos( math.rad( hue ) )
    y = sat / 100 * math.sin( math.rad( hue ) )
  end
  x, y = x + dx, y + dy
  local radius = math.sqrt( x * x + y * y )
  if radius > 1 then x, y, radius = x / radius, y / radius, 1 end
  local newHue = math.deg( math.atan2( y, x ) ) % 360
  LrDevelopController.setValue( ids[ 1 ], newHue )
  LrDevelopController.setValue( ids[ 2 ], radius * 100 )
  wheelShadow[ name ] = {
    x = x, y = y,
    hue = LrDevelopController.getValue( ids[ 1 ] ),
    sat = LrDevelopController.getValue( ids[ 2 ] ),
  }
  return ids[ 1 ], newHue, ids[ 2 ], radius * 100
end

function Adjust.reset( param )
  LrDevelopController.resetToDefault( param )
  shadow[ param ] = nil
  wheelShadow = {}
  local v = LrDevelopController.getValue( param )
  return type( v ) == 'number' and v or nil
end

-- "Exposure=0.01 @shadow=0.1,-0.2" -> applies each, returns "Exposure=0.35 ..."
function Adjust.batch( text )
  local out = {}
  local function report( id, value )
    if id and value then out[ #out + 1 ] = string.format( '%s=%.4g', id, value ) end
  end
  for id, value in text:gmatch( '(%S+)=(%S+)' ) do
    if id:sub( 1, 1 ) == '@' then
      local x, y = value:match( '^([^,]+),([^,]+)$' )
      x, y = tonumber( x ), tonumber( y )
      if x and y then
        local hueId, hue, satId, sat = Adjust.wheel( id:sub( 2 ), x, y )
        report( hueId, hue )
        report( satId, sat )
      end
    elseif tonumber( value ) then
      report( id, Adjust.param( id, tonumber( value ) ) )
    end
  end
  return table.concat( out, ' ' )
end

return Adjust
