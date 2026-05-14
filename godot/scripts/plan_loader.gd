class_name PlanLoader
extends RefCounted

static func resolve_plan_path(default_path: String) -> String:
	var args := OS.get_cmdline_user_args()
	for index in range(args.size()):
		if args[index] == "--plan" and index + 1 < args.size():
			return args[index + 1]
		if args[index].ends_with(".3d-plan.json"):
			return args[index]
	return ProjectSettings.globalize_path(default_path)


static func load_plan(path: String) -> Dictionary:
	var file := FileAccess.open(path, FileAccess.READ)
	if file == null:
		push_error("Could not open 3D plan: %s" % path)
		return {}
	var parsed = JSON.parse_string(file.get_as_text())
	if typeof(parsed) != TYPE_DICTIONARY:
		push_error("3D plan is not a JSON object: %s" % path)
		return {}
	if parsed.get("format", "") != "crossed-3d-plan":
		push_error("Unsupported 3D plan format: %s" % parsed.get("format", ""))
		return {}
	return parsed
