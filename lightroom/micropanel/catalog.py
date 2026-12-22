"""What a control can be assigned to in Lightroom.

Parameter ids are the names LrDevelopController.getValue/setValue accept. Action
ids are keys of the ACTIONS table in MicroPanel.lrplugin/Actions.lua (a test
keeps the two in step).
"""

COLORS = ["Red", "Orange", "Yellow", "Green", "Aqua", "Blue", "Purple", "Magenta"]


def _params():
    yield "Basic", [
        ("Temperature", "Temperature"), ("Tint", "Tint"), ("Exposure", "Exposure"),
        ("Contrast", "Contrast"), ("Highlights", "Highlights"), ("Shadows", "Shadows"),
        ("Whites", "Whites"), ("Blacks", "Blacks"), ("Texture", "Texture"),
        ("Clarity", "Clarity"), ("Dehaze", "Dehaze"), ("Vibrance", "Vibrance"),
        ("Saturation", "Saturation"),
    ]
    yield "Color grading", [
        ("SplitToningShadowHue", "Shadows hue"),
        ("SplitToningShadowSaturation", "Shadows saturation"),
        ("ColorGradeShadowLum", "Shadows luminance"),
        ("ColorGradeMidtoneHue", "Midtones hue"),
        ("ColorGradeMidtoneSat", "Midtones saturation"),
        ("ColorGradeMidtoneLum", "Midtones luminance"),
        ("SplitToningHighlightHue", "Highlights hue"),
        ("SplitToningHighlightSaturation", "Highlights saturation"),
        ("ColorGradeHighlightLum", "Highlights luminance"),
        ("ColorGradeGlobalHue", "Global hue"),
        ("ColorGradeGlobalSat", "Global saturation"),
        ("ColorGradeGlobalLum", "Global luminance"),
        ("ColorGradeBlending", "Blending"), ("SplitToningBalance", "Balance"),
    ]
    for kind in ("Hue", "Saturation", "Luminance"):
        yield "Mixer: " + kind.lower(), [
            ("%sAdjustment%s" % (kind, c), "%s %s" % (c, kind.lower())) for c in COLORS]
    yield "B&W mixer", [("GrayMixer" + c, c + " gray") for c in COLORS]
    yield "Tone curve", [
        ("ParametricHighlights", "Curve highlights"), ("ParametricLights", "Curve lights"),
        ("ParametricDarks", "Curve darks"), ("ParametricShadows", "Curve shadows"),
        ("ParametricShadowSplit", "Curve shadow split"),
        ("ParametricMidtoneSplit", "Curve midtone split"),
        ("ParametricHighlightSplit", "Curve highlight split"),
    ]
    yield "Detail", [
        ("Sharpness", "Sharpening"), ("SharpenRadius", "Sharpen radius"),
        ("SharpenDetail", "Sharpen detail"), ("SharpenEdgeMasking", "Sharpen masking"),
        ("LuminanceSmoothing", "Luminance noise"),
        ("LuminanceNoiseReductionDetail", "Luminance noise detail"),
        ("LuminanceNoiseReductionContrast", "Luminance noise contrast"),
        ("ColorNoiseReduction", "Color noise"),
        ("ColorNoiseReductionDetail", "Color noise detail"),
        ("ColorNoiseReductionSmoothness", "Color noise smoothness"),
    ]
    yield "Effects", [
        ("PostCropVignetteAmount", "Vignette amount"),
        ("PostCropVignetteMidpoint", "Vignette midpoint"),
        ("PostCropVignetteFeather", "Vignette feather"),
        ("PostCropVignetteRoundness", "Vignette roundness"),
        ("PostCropVignetteHighlightContrast", "Vignette highlights"),
        ("GrainAmount", "Grain amount"), ("GrainSize", "Grain size"),
        ("GrainFrequency", "Grain roughness"),
    ]
    yield "Transform and lens", [
        ("straightenAngle", "Straighten"),
        ("PerspectiveVertical", "Transform vertical"),
        ("PerspectiveHorizontal", "Transform horizontal"),
        ("PerspectiveRotate", "Transform rotate"), ("PerspectiveScale", "Transform scale"),
        ("PerspectiveAspect", "Transform aspect"), ("PerspectiveX", "Transform X offset"),
        ("PerspectiveY", "Transform Y offset"),
        ("LensManualDistortionAmount", "Lens distortion"),
        ("LensProfileDistortionScale", "Profile distortion"),
        ("LensProfileVignettingScale", "Profile vignetting"),
        ("DefringePurpleAmount", "Defringe purple"), ("DefringeGreenAmount", "Defringe green"),
    ]
    yield "Calibration", [
        ("ShadowTint", "Calibration shadow tint"),
        ("RedHue", "Red primary hue"), ("RedSaturation", "Red primary saturation"),
        ("GreenHue", "Green primary hue"), ("GreenSaturation", "Green primary saturation"),
        ("BlueHue", "Blue primary hue"), ("BlueSaturation", "Blue primary saturation"),
    ]
    yield "Selected mask", [
        ("local_" + p, "Mask " + label) for p, label in [
            ("Exposure", "exposure"), ("Contrast", "contrast"), ("Highlights", "highlights"),
            ("Shadows", "shadows"), ("Whites", "whites"), ("Blacks", "blacks"),
            ("Temperature", "temperature"), ("Tint", "tint"), ("Hue", "hue"),
            ("Saturation", "saturation"), ("Texture", "texture"), ("Clarity", "clarity"),
            ("Dehaze", "dehaze"), ("Sharpness", "sharpness"), ("LuminanceNoise", "noise"),
            ("Moire", "moire"), ("Defringe", "defringe"), ("Amount", "amount")]]


PARAM_GROUPS = [{"name": g, "params": [{"id": i, "label": l} for i, l in ps]}
                for g, ps in _params()]
PARAMS = {p["id"]: p["label"] for g in PARAM_GROUPS for p in g["params"]}

WHEELS = {"shadow": "Shadows wheel", "midtone": "Midtones wheel",
          "highlight": "Highlights wheel", "global": "Global wheel"}

ACTION_GROUPS = [{"name": g, "actions": [{"id": i, "label": l} for i, l in a]} for g, a in [
    ("Edit", [
        ("undo", "Undo"), ("redo", "Redo"),
        ("copy_settings", "Copy develop settings"), ("paste_settings", "Paste develop settings"),
        ("auto_tone", "Auto tone"), ("auto_wb", "Auto white balance"),
        ("reset_all", "Reset all develop settings"), ("reset_crop", "Reset crop"),
        ("reset_transforms", "Reset transform"), ("reset_masks", "Remove all masks"),
        ("reset_healing", "Remove all healing"),
        ("snapshot", "Create snapshot"), ("virtual_copy", "Create virtual copy"),
        ("edit_in_photoshop", "Edit in Photoshop"),
    ]),
    ("Panel switches", [
        ("toggle_grading", "Color grading on/off"), ("toggle_mixer", "Color mixer on/off"),
        ("toggle_curve", "Tone curve on/off"), ("toggle_detail", "Detail on/off"),
        ("toggle_effects", "Effects on/off"), ("toggle_lens", "Lens corrections on/off"),
        ("toggle_masks", "All masks on/off"),
    ]),
    ("View", [
        ("before_after", "Before / after"), ("before_after_split", "Before / after side by side"),
        ("before_after_vertical", "Before / after top and bottom"),
        ("clipping", "Show clipping"), ("zoom_toggle", "Toggle zoom"),
        ("zoom_in", "Zoom in"), ("zoom_out", "Zoom out"),
        ("fullscreen", "Full screen preview"), ("screen_mode", "Next screen mode"),
        ("grid", "Library grid"), ("loupe", "Library loupe"), ("compare", "Compare view"),
        ("survey", "Survey view"), ("develop", "Develop module"), ("library", "Library module"),
    ]),
    ("Photo", [
        ("next_photo", "Next photo"), ("previous_photo", "Previous photo"),
        ("pick", "Flag as pick"), ("reject", "Flag as reject"), ("unflag", "Remove flag"),
        ("rating_up", "Increase rating"), ("rating_down", "Decrease rating"),
    ] + [("rating_%d" % n, "Rating %d" % n) for n in range(6)] + [
        ("label_red", "Red label"), ("label_yellow", "Yellow label"),
        ("label_green", "Green label"), ("label_blue", "Blue label"),
        ("label_purple", "Purple label"),
        ("rotate_left", "Rotate left"), ("rotate_right", "Rotate right"),
    ]),
    ("Tools", [
        ("crop_tool", "Crop tool"), ("heal_tool", "Healing tool"),
        ("mask_tool", "Masking tool"), ("close_tool", "Close tool"),
    ]),
    ("Masks", [
        ("mask_subject", "New mask: subject"), ("mask_sky", "New mask: sky"),
        ("mask_background", "New mask: background"), ("mask_people", "New mask: people"),
        ("mask_brush", "New mask: brush"), ("mask_linear", "New mask: linear gradient"),
        ("mask_radial", "New mask: radial gradient"),
        ("mask_luminance", "New mask: luminance range"), ("mask_color", "New mask: color range"),
        ("mask_next", "Next mask"), ("mask_previous", "Previous mask"),
        ("mask_invert", "Duplicate and invert mask"), ("mask_delete", "Delete mask"),
        ("mask_overlay", "Mask overlay on/off"),
    ]),
]]
ACTIONS = {a["id"]: a["label"] for g in ACTION_GROUPS for a in g["actions"]}


def as_json():
    return {"params": PARAM_GROUPS, "actions": ACTION_GROUPS,
            "wheels": [{"id": k, "label": v} for k, v in WHEELS.items()]}
