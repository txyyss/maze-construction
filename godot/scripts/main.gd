extends Node3D

const PlanLoaderScript = preload("res://scripts/plan_loader.gd")
const MazeBuilderScript = preload("res://scripts/maze_builder.gd")
const PlayerControllerScript = preload("res://scripts/player_controller.gd")
const CameraControllerScript = preload("res://scripts/camera_controller.gd")
const InputActionsScript = preload("res://scripts/input_actions.gd")
const ExploredTrailScript = preload("res://scripts/explored_trail.gd")
const AutoSolverScript = preload("res://scripts/auto_solver.gd")

@export var default_plan_path := "res://../crossed-art.3d-plan.json"
@export var hdri_environment_path := "res://../quadrangle_cloudy_4k.exr"
@export var use_hdri_environment := true


func _ready() -> void:
	InputActionsScript.ensure_defaults()
	_setup_environment()
	var plan_path: String = PlanLoaderScript.resolve_plan_path(default_plan_path)
	var plan: Dictionary = PlanLoaderScript.load_plan(plan_path)
	if plan.is_empty():
		return

	var builder := MazeBuilderScript.new()
	builder.name = "MazeBuilder"
	add_child(builder)
	builder.build(plan)

	var player := PlayerControllerScript.new()
	add_child(player)
	player.set_walk_graph(plan["walk_graph"])

	var trail := ExploredTrailScript.new()
	trail.player_path = player.get_path()
	trail.apply_plan_options(plan.get("parameters", plan.get("options", {})))
	add_child(trail)

	var auto_solver := AutoSolverScript.new()
	auto_solver.player_path = player.get_path()
	auto_solver.set_walk_graph(plan["walk_graph"])
	add_child(auto_solver)

	var camera_rig := CameraControllerScript.new()
	camera_rig.target_path = player.get_path()
	camera_rig.set_walk_graph(plan["walk_graph"])
	add_child(camera_rig)
	player.camera_controller_path = camera_rig.get_path()


func _setup_environment() -> void:
	var world := WorldEnvironment.new()
	var environment := Environment.new()
	environment.background_mode = Environment.BG_COLOR
	environment.background_color = Color(0.70, 0.76, 0.86)
	if use_hdri_environment and _apply_hdri_environment(environment, hdri_environment_path):
		environment.ambient_light_source = Environment.AMBIENT_SOURCE_SKY
		environment.ambient_light_sky_contribution = 1.0
		environment.ambient_light_energy = 0.7
		environment.reflected_light_source = Environment.REFLECTION_SOURCE_SKY
	else:
		environment.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
		environment.ambient_light_color = Color.WHITE
		environment.ambient_light_energy = 0.75
	environment.ssao_enabled = true
	environment.ssao_radius = 3.0
	environment.ssao_intensity = 0.85
	environment.ssao_power = 1.25
	world.environment = environment
	add_child(world)

	var sun := DirectionalLight3D.new()
	sun.name = "SoftSun"
	sun.rotation_degrees = Vector3(-48.0, 35.0, 0.0)
	sun.light_energy = 0.22
	sun.shadow_enabled = true
	add_child(sun)


func _apply_hdri_environment(environment: Environment, path: String) -> bool:
	var texture := _load_panorama_texture(path)
	if texture == null:
		return false
	var sky_material := PanoramaSkyMaterial.new()
	sky_material.panorama = texture
	var sky := Sky.new()
	sky.sky_material = sky_material
	environment.sky = sky
	return true


func _load_panorama_texture(path: String) -> Texture2D:
	var image := Image.new()
	var global_path := ProjectSettings.globalize_path(path) if path.begins_with("res://") or path.begins_with("user://") else path
	if not FileAccess.file_exists(global_path):
		return null
	var error := image.load(global_path)
	if error != OK:
		push_warning("Could not load HDRI environment: %s" % global_path)
		return null
	return ImageTexture.create_from_image(image)
