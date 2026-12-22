-- One-shot commands. Keys match the action ids in micropanel/catalog.py.
-- Every entry runs in its own async task, so it may yield.
local LrApplication = import 'LrApplication'
local LrApplicationView = import 'LrApplicationView'
local LrDate = import 'LrDate'
local LrDevelopController = import 'LrDevelopController'
local LrDialogs = import 'LrDialogs'
local LrSelection = import 'LrSelection'
local LrTasks = import 'LrTasks'
local LrUndo = import 'LrUndo'

local Actions = {}
local A = {}
Actions.table = A

local WRITE = { timeout = 5 }

local function photo()
  return LrApplication.activeCatalog():getTargetPhoto()
end

local function write( name, func )
  local catalog = LrApplication.activeCatalog()
  local p = catalog:getTargetPhoto()
  if p then
    catalog:withWriteAccessDo( name, function() func( p, catalog ) end, WRITE )
  end
end

-- Develop-only functions raise an error in other modules.
local function inDevelop( func, ... )
  local args, n = { ... }, select( '#', ... )
  return function()
    if LrApplicationView.getCurrentModuleName() ~= 'develop' then
      LrApplicationView.switchToModule( 'develop' )
      for _ = 1, 40 do
        LrTasks.sleep( 0.05 )
        if LrApplicationView.getCurrentModuleName() == 'develop' then break end
      end
      LrTasks.sleep( 0.2 )
    end
    if photo() then func( unpack( args, 1, n ) ) end
  end
end

local C = LrDevelopController

-- Edit
A.undo = function() if LrUndo.canUndo() then LrUndo.undo() end end
A.redo = function() if LrUndo.canRedo() then LrUndo.redo() end end
A.auto_tone = inDevelop( C.setAutoTone )
A.auto_wb = inDevelop( C.setAutoWhiteBalance )
A.reset_all = inDevelop( C.resetAllDevelopAdjustments )
A.reset_crop = inDevelop( C.resetCrop )
A.reset_transforms = inDevelop( C.resetTransforms )
A.reset_masks = inDevelop( C.resetMasking )
A.reset_healing = inDevelop( C.resetHealing )
A.edit_in_photoshop = inDevelop( C.editInPhotoshop )

-- Framing, masks and healing belong to one picture, so paste leaves them alone.
local PER_PHOTO = {
  '^Crop', '^MaskGroup', '^Retouch', '^RedEye', '^Upright', '^Perspective',
  '^GradientBased', '^CircularGradientBased', '^PaintBased', '^orientation$', '^LensBlur$',
}
local copied

A.copy_settings = function()
  local p = photo()
  if not p then return end
  copied = {}
  for key, value in pairs( p:getDevelopSettings() ) do
    local keep = true
    for _, pattern in ipairs( PER_PHOTO ) do
      if key:find( pattern ) then keep = false break end
    end
    if keep then copied[ key ] = value end
  end
  LrDialogs.showBezel( 'Develop settings copied' )
end

A.paste_settings = function()
  if not copied then
    LrDialogs.showBezel( 'Nothing copied yet' )
    return
  end
  write( 'Paste settings from panel', function( p )
    p:applyDevelopSettings( copied, 'Paste from panel' )
  end )
end

A.snapshot = function()
  write( 'Create snapshot', function( p )
    p:createDevelopSnapshot( 'Panel ' .. LrDate.timeToUserFormat( LrDate.currentTime(), '%Y-%m-%d %H:%M:%S' ) )
  end )
  LrDialogs.showBezel( 'Snapshot created' )
end

A.virtual_copy = function()
  if photo() then LrApplication.activeCatalog():createVirtualCopies() end
end

-- LrDevelopController cannot set the Enable* switches; develop settings can.
local function toggle( key, label )
  return function()
    write( label .. ' on/off', function( p )
      local value = p:getDevelopSettings()[ key ]
      p:applyDevelopSettings( { [ key ] = value == false } )
      LrDialogs.showBezel( label .. ( value == false and ' on' or ' off' ) )
    end )
  end
end
A.toggle_grading = toggle( 'EnableSplitToning', 'Color grading' )
A.toggle_mixer = toggle( 'EnableColorAdjustments', 'Color mixer' )
A.toggle_curve = toggle( 'EnableToneCurve', 'Tone curve' )
A.toggle_detail = toggle( 'EnableDetail', 'Detail' )
A.toggle_effects = toggle( 'EnableEffects', 'Effects' )
A.toggle_lens = toggle( 'EnableLensCorrections', 'Lens corrections' )
A.toggle_masks = toggle( 'EnableMaskGroupBasedCorrections', 'Masks' )

-- View. The SDK cannot report which Develop view is showing, so remember it.
local developView
local function toggleView( name )
  return inDevelop( function()
    developView = developView ~= name and name or nil
    LrApplicationView.showView( developView or 'develop_loupe' )
  end )
end
A.before_after = toggleView( 'develop_before' )
A.before_after_split = toggleView( 'develop_before_after_horiz' )
A.before_after_vertical = toggleView( 'develop_before_after_vert' )
A.clipping = inDevelop( C.showClipping )
A.zoom_toggle = function() LrApplicationView.toggleZoom() end
A.zoom_in = function() LrApplicationView.zoomInSome() end
A.zoom_out = function() LrApplicationView.zoomOutSome() end
A.fullscreen = function() LrApplicationView.fullscreenPreview() end
A.screen_mode = function() LrApplicationView.nextScreenMode() end
for _, view in ipairs { 'grid', 'loupe', 'compare', 'survey' } do
  A[ view ] = function() LrApplicationView.showView( view ) end
end
A.develop = function() LrApplicationView.switchToModule( 'develop' ) end
A.library = function() LrApplicationView.switchToModule( 'library' ) end

-- Photo
A.next_photo = function() LrSelection.nextPhoto() end
A.previous_photo = function() LrSelection.previousPhoto() end
A.pick = function() LrSelection.flagAsPick() end
A.reject = function() LrSelection.flagAsReject() end
A.unflag = function() LrSelection.removeFlag() end
A.rating_up = function() LrSelection.increaseRating() end
A.rating_down = function() LrSelection.decreaseRating() end
for n = 0, 5 do
  A[ 'rating_' .. n ] = function() LrSelection.setRating( n ) end
end
A.label_red = function() LrSelection.toggleRedLabel() end
A.label_yellow = function() LrSelection.toggleYellowLabel() end
A.label_green = function() LrSelection.toggleGreenLabel() end
A.label_blue = function() LrSelection.toggleBlueLabel() end
A.label_purple = function() LrSelection.togglePurpleLabel() end
A.rotate_left = function() write( 'Rotate left', function( p ) p:rotateLeft() end ) end
A.rotate_right = function() write( 'Rotate right', function( p ) p:rotateRight() end ) end

-- Tools: pressing the key again closes the tool.
local function tool( name, open )
  return inDevelop( function()
    if C.getSelectedTool() == name then
      C.selectTool( 'loupe' )
    else
      open()
    end
  end )
end
A.crop_tool = tool( 'crop', function() C.selectTool( 'crop' ) end )
A.heal_tool = tool( 'dust', function() C.goToHealing() end )
A.mask_tool = tool( 'masking', function() C.goToMasking() end )
A.close_tool = inDevelop( C.selectTool, 'loupe' )

-- Masks
A.mask_subject = inDevelop( C.createNewMask, 'aiSelection', 'subject' )
A.mask_sky = inDevelop( C.createNewMask, 'aiSelection', 'sky' )
A.mask_background = inDevelop( C.createNewMask, 'aiSelection', 'background' )
A.mask_people = inDevelop( C.createNewMask, 'aiSelection', 'people' )
A.mask_brush = inDevelop( C.createNewMask, 'brush' )
A.mask_linear = inDevelop( C.createNewMask, 'gradient' )
A.mask_radial = inDevelop( C.createNewMask, 'radialGradient' )
A.mask_luminance = inDevelop( C.createNewMask, 'rangeMask', 'luminance' )
A.mask_color = inDevelop( C.createNewMask, 'rangeMask', 'color' )

local function maskId( mask )
  return type( mask ) == 'table' and ( mask.id or mask.ID ) or mask
end

local function stepMask( step )
  return inDevelop( function()
    if C.getSelectedTool() ~= 'masking' then
      C.goToMasking()
      LrTasks.sleep( 0.1 )
    end
    local masks = C.getAllMasks()
    if type( masks ) ~= 'table' or #masks == 0 then
      LrDialogs.showBezel( 'No masks on this photo' )
      return
    end
    local current, index = maskId( C.getSelectedMask() ), nil
    for i, mask in ipairs( masks ) do
      if current ~= nil and maskId( mask ) == current then index = i end
    end
    if index then
      index = ( index - 1 + step ) % #masks + 1
    else
      index = step > 0 and 1 or #masks
    end
    C.selectMask( maskId( masks[ index ] ) )
  end )
end
A.mask_next = stepMask( 1 )
A.mask_previous = stepMask( -1 )

local function onSelectedMask( func )
  return inDevelop( function()
    local id = maskId( C.getSelectedMask() )
    if id == nil then
      LrDialogs.showBezel( 'Select a mask first' )
    else
      func( id )
    end
  end )
end
A.mask_invert = onSelectedMask( function( id ) C.duplicateAndInvertMask( id ) end )
A.mask_delete = onSelectedMask( function( id ) C.deleteMask( id ) end )
A.mask_overlay = inDevelop( C.toggleOverlay )

function Actions.applyPreset( name )
  for _, folder in ipairs( LrApplication.developPresetFolders() ) do
    for _, preset in ipairs( folder:getDevelopPresets() ) do
      if preset:getName() == name then
        write( 'Apply preset ' .. name, function( p ) p:applyDevelopPreset( preset ) end )
        LrDialogs.showBezel( name )
        return
      end
    end
  end
  LrDialogs.showBezel( 'Preset not found: ' .. name )
end

return Actions
