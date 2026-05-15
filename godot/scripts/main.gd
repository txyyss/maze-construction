extends Node3D

const PlanLoaderScript = preload("res://scripts/plan_loader.gd")
const MazeBuilderScript = preload("res://scripts/maze_builder.gd")
const PlayerControllerScript = preload("res://scripts/player_controller.gd")
const CameraControllerScript = preload("res://scripts/camera_controller.gd")
const InputActionsScript = preload("res://scripts/input_actions.gd")
const ExploredTrailScript = preload("res://scripts/explored_trail.gd")
const AutoSolverScript = preload("res://scripts/auto_solver.gd")

@export var default_plan_path := "res://../crossed-art.3d-plan.json"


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
	environment.background_color = Color(0.62, 0.70, 0.82)
	environment.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	environment.ambient_light_color = Color.WHITE
	environment.ambient_light_energy = 0.65
	world.environment = environment
	add_child(world)

	var sun := DirectionalLight3D.new()
	sun.name = "Sun"
	sun.rotation_degrees = Vector3(-48.0, 35.0, 0.0)
	sun.light_energy = 1.1
	sun.shadow_enabled = true
	add_child(sun)
