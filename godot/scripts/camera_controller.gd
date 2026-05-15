class_name CameraController
extends Node3D

const MazeInputActions = preload("res://scripts/input_actions.gd")
const PlanCoordinates = preload("res://scripts/plan_coordinates.gd")

@export var target_path: NodePath
@export var distance := 42.0
@export var height := 24.0
@export var look_height := 2.0
@export var follow_lerp := 10.0
@export var orbit_yaw_degrees := 0.0
@export_range(0.0, 90.0, 1.0) var pitch_degrees := 28.0
@export var orbit_rotate_speed_degrees := 90.0
@export var pitch_rotate_speed_degrees := 45.0
@export var mouse_orbit_sensitivity := 0.005
@export var min_distance := 8.0
@export var max_distance := 1000.0
@export var mouse_zoom_factor := 0.88
@export var keyboard_zoom_speed := 48.0

var camera: Camera3D
var overview := false
var overview_center := Vector3.ZERO
var overview_distance := 80.0
var _orbit_yaw := 0.0
var _pitch := 0.0
var _tab_was_pressed := false


func _ready() -> void:
	_orbit_yaw = deg_to_rad(orbit_yaw_degrees)
	_pitch = deg_to_rad(pitch_degrees)
	camera = Camera3D.new()
	camera.name = "FollowCamera"
	camera.fov = 62.0
	camera.near = 0.05
	camera.far = 5000.0
	add_child(camera)


func _unhandled_input(event: InputEvent) -> void:
	if overview:
		return
	if event is InputEventMouseMotion and Input.is_action_pressed(MazeInputActions.CAMERA_ORBIT_MOUSE):
		_orbit_yaw -= event.relative.x * mouse_orbit_sensitivity
		_pitch = clampf(_pitch - event.relative.y * mouse_orbit_sensitivity, 0.0, PI / 2.0)
	elif event is InputEventMagnifyGesture:
		_set_distance(distance / maxf(event.factor, 0.01))
	elif event is InputEventMouseButton:
		if event.is_action_pressed(MazeInputActions.CAMERA_ZOOM_IN):
			_set_distance(distance * mouse_zoom_factor)
		elif event.is_action_pressed(MazeInputActions.CAMERA_ZOOM_OUT):
			_set_distance(distance / mouse_zoom_factor)


func _process(delta: float) -> void:
	var tab_pressed := Input.is_action_pressed(MazeInputActions.CAMERA_TOGGLE_OVERVIEW)
	if tab_pressed and not _tab_was_pressed:
		overview = not overview
	_tab_was_pressed = tab_pressed

	var target := get_node_or_null(target_path) as Node3D
	if overview:
		var desired_overview_position := overview_center + Vector3(0.0, overview_distance, overview_distance * 0.55)
		camera.global_position = camera.global_position.lerp(desired_overview_position, min(1.0, follow_lerp * delta))
		camera.look_at(overview_center, Vector3.UP)
		return
	if target == null:
		return
	_update_orbit(delta)
	_update_zoom(delta)
	var desired_position := target.global_position + _camera_offset() * distance
	camera.global_position = camera.global_position.lerp(desired_position, min(1.0, follow_lerp * delta))
	camera.look_at(target.global_position + Vector3.UP * look_height, Vector3.UP)


func set_walk_graph(walk_graph: Dictionary) -> void:
	var min_point := Vector3(INF, INF, INF)
	var max_point := Vector3(-INF, -INF, -INF)
	for node in walk_graph.get("nodes", []):
		var point := PlanCoordinates.point3(node["position"])
		min_point = min_point.min(point)
		max_point = max_point.max(point)
	if min_point.x == INF:
		return
	overview_center = (min_point + max_point) / 2.0
	var span: float = maxf(max_point.x - min_point.x, max_point.z - min_point.z)
	overview_distance = maxf(span * 0.85, 50.0)
	distance = maxf(span * 0.16, 34.0)
	height = distance * sin(_pitch)


func camera_forward_flat() -> Vector3:
	return -_camera_offset_flat()


func camera_right_flat() -> Vector3:
	return camera_forward_flat().cross(Vector3.UP).normalized()


func _update_orbit(delta: float) -> void:
	var yaw_input := 0.0
	if Input.is_action_pressed(MazeInputActions.CAMERA_ORBIT_LEFT):
		yaw_input -= 1.0
	if Input.is_action_pressed(MazeInputActions.CAMERA_ORBIT_RIGHT):
		yaw_input += 1.0
	if yaw_input != 0.0:
		_orbit_yaw += deg_to_rad(orbit_rotate_speed_degrees) * yaw_input * delta
	var pitch_input := 0.0
	if Input.is_action_pressed(MazeInputActions.CAMERA_PITCH_UP):
		pitch_input += 1.0
	if Input.is_action_pressed(MazeInputActions.CAMERA_PITCH_DOWN):
		pitch_input -= 1.0
	if pitch_input != 0.0:
		_pitch = clampf(
			_pitch + deg_to_rad(pitch_rotate_speed_degrees) * pitch_input * delta,
			0.0,
			PI / 2.0,
		)
	height = distance * sin(_pitch)


func _update_zoom(delta: float) -> void:
	var zoom_input := 0.0
	if Input.is_action_pressed(MazeInputActions.CAMERA_ZOOM_IN):
		zoom_input -= 1.0
	if Input.is_action_pressed(MazeInputActions.CAMERA_ZOOM_OUT):
		zoom_input += 1.0
	if zoom_input != 0.0:
		_set_distance(distance + zoom_input * keyboard_zoom_speed * delta)


func _set_distance(value: float) -> void:
	distance = clampf(value, min_distance, max_distance)
	height = distance * sin(_pitch)


func _camera_offset() -> Vector3:
	var horizontal := cos(_pitch)
	return Vector3(
		sin(_orbit_yaw) * horizontal,
		sin(_pitch),
		cos(_orbit_yaw) * horizontal,
	).normalized()


func _camera_offset_flat() -> Vector3:
	return Vector3(sin(_orbit_yaw), 0.0, cos(_orbit_yaw)).normalized()
