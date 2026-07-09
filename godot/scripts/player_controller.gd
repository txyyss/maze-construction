class_name PlayerController
extends Node3D

const MazeInputActions = preload("res://scripts/input_actions.gd")
const PlanCoordinates = preload("res://scripts/plan_coordinates.gd")

@export var move_speed := 20.0
@export var visual_lift := 1.15
@export var camera_controller_path: NodePath

var _speed_multiplier := 1.0
var _nodes: Dictionary = {}
var _adjacency: Dictionary = {}
var _start_node := ""
var _current_node := ""
var _path: Array[Vector3] = []
var _path_index := 0
var _segment_progress := 0.0
var _explored_route: Array[String] = []
var _moving_from_node := ""
var _moving_to_node := ""
var _moving_back_to_previous_node := false
var _manual_input_enabled := true


func _ready() -> void:
	name = "Player"
	var marker := MeshInstance3D.new()
	marker.name = "Marker"
	marker.position = Vector3.UP * visual_lift
	var mesh := SphereMesh.new()
	mesh.radius = 1.25
	mesh.height = 2.5
	marker.mesh = mesh
	var material := StandardMaterial3D.new()
	material.albedo_color = Color(0.1, 0.35, 0.95)
	material.roughness = 0.6
	marker.material_override = material
	add_child(marker)


func set_walk_graph(walk_graph: Dictionary) -> void:
	_reset_motion_state()
	_nodes.clear()
	_adjacency.clear()
	for node in walk_graph.get("nodes", []):
		var node_id := str(node["id"])
		_nodes[node_id] = PlanCoordinates.point3(node["position"])
		_adjacency[node_id] = []
	for edge in walk_graph.get("edges", []):
		_add_edge(edge)
	_start_node = str(walk_graph.get("start_node", ""))
	if _start_node == "" and not _nodes.is_empty():
		_start_node = _nodes.keys()[0]
	reset_to_start()


func _reset_motion_state() -> void:
	_current_node = ""
	_start_node = ""
	_path.clear()
	_path_index = 0
	_segment_progress = 0.0
	_explored_route.clear()
	_moving_from_node = ""
	_moving_to_node = ""
	_moving_back_to_previous_node = false
	_manual_input_enabled = true
	_speed_multiplier = 1.0


func _process(delta: float) -> void:
	if not _path.is_empty():
		_advance_along_path(delta)
		return
	if not _manual_input_enabled:
		return
	var desired := _desired_direction()
	if desired.length_squared() == 0.0 or _current_node == "":
		return
	var edge := _choose_edge(desired)
	if edge.is_empty():
		return
	_start_path(edge)


func _start_path(edge: Dictionary) -> void:
	var points: Array[Vector3] = edge["points"]
	_path = points.duplicate()
	_path_index = 0
	_segment_progress = 0.0
	_moving_from_node = _current_node
	_moving_to_node = str(edge["to"])
	_moving_back_to_previous_node = (
		_explored_route.size() >= 2
		and _explored_route[-1] == _moving_from_node
		and _explored_route[-2] == _moving_to_node
	)


func set_manual_input_enabled(enabled: bool) -> void:
	_manual_input_enabled = enabled


func set_speed_multiplier(multiplier: float) -> void:
	_speed_multiplier = maxf(multiplier, 1.0)


func reset_to_start() -> void:
	if _start_node == "" or not _nodes.has(_start_node):
		return
	_path.clear()
	_path_index = 0
	_segment_progress = 0.0
	_current_node = _start_node
	_moving_from_node = ""
	_moving_to_node = ""
	_moving_back_to_previous_node = false
	position = _nodes[_current_node]
	_explored_route = [_current_node]


func is_moving() -> bool:
	return not _path.is_empty()


func current_node_id() -> String:
	return _current_node


func explored_route() -> Array[String]:
	return _explored_route.duplicate()


func has_neighbor(node_id: String) -> bool:
	return not _edge_to_neighbor(node_id).is_empty()


func move_to_neighbor(node_id: String) -> bool:
	if is_moving() or _current_node == "":
		return false
	var edge := _edge_to_neighbor(node_id)
	if edge.is_empty():
		return false
	_start_path(edge)
	return true


func _add_edge(edge: Dictionary) -> void:
	var left := str(edge["from"])
	var right := str(edge["to"])
	var points := _polyline_to_godot(edge["polyline"])
	_adjacency[left].append({"to": right, "points": points})
	var reversed_points := points.duplicate()
	reversed_points.reverse()
	_adjacency[right].append({"to": left, "points": reversed_points})


func _edge_to_neighbor(node_id: String) -> Dictionary:
	for edge in _adjacency.get(_current_node, []):
		if str(edge["to"]) == node_id:
			return edge
	return {}


func _advance_along_path(delta: float) -> void:
	while not _path.is_empty() and _path_index < _path.size() - 1:
		var start := _path[_path_index]
		var end := _path[_path_index + 1]
		var length := start.distance_to(end)
		if length == 0.0:
			_path_index += 1
			_segment_progress = 0.0
			continue
		_segment_progress += move_speed * _speed_multiplier * delta / length
		if _segment_progress < 1.0:
			position = start.lerp(end, _segment_progress)
			return
		position = end
		_path_index += 1
		_segment_progress = 0.0
	_finish_path()


func get_explored_trail_state() -> Dictionary:
	var route := _explored_route.duplicate()
	if not _path.is_empty() and not _moving_back_to_previous_node and _moving_to_node != "":
		route.append(_moving_to_node)
	var points: Array[Vector3] = []
	for node_id in route:
		if node_id in _nodes:
			points.append(_nodes[node_id])
	return {
		"nodes": points,
		"tip": position if points.size() >= 2 else null,
	}


func _finish_path() -> void:
	_path = []
	if _moving_to_node != "":
		_current_node = _moving_to_node
		_update_explored_route()
	_moving_from_node = ""
	_moving_to_node = ""
	_moving_back_to_previous_node = false
	if _current_node in _nodes:
		position = _nodes[_current_node]


func _update_explored_route() -> void:
	if _explored_route.is_empty():
		_explored_route = [_current_node]
		return
	if _moving_back_to_previous_node:
		_explored_route.pop_back()
		return
	var existing_index := _explored_route.find(_current_node)
	if existing_index >= 0:
		_explored_route.resize(existing_index + 1)
	else:
		_explored_route.append(_current_node)


func _choose_edge(desired: Vector3) -> Dictionary:
	var best_edge: Dictionary = {}
	var best_score := 0.35
	for edge in _adjacency.get(_current_node, []):
		var points: Array[Vector3] = edge["points"]
		if points.size() < 2:
			continue
		var delta := points[-1] - points[0]
		delta.y = 0.0
		if delta.length_squared() == 0.0:
			continue
		var direction := delta.normalized()
		var score := direction.dot(desired)
		if score > best_score:
			best_score = score
			best_edge = edge
	return best_edge


func _desired_direction() -> Vector3:
	var input := Vector2.ZERO
	if Input.is_action_pressed(MazeInputActions.MOVE_FORWARD):
		input.y += 1.0
	if Input.is_action_pressed(MazeInputActions.MOVE_BACKWARD):
		input.y -= 1.0
	if Input.is_action_pressed(MazeInputActions.MOVE_LEFT):
		input.x -= 1.0
	if Input.is_action_pressed(MazeInputActions.MOVE_RIGHT):
		input.x += 1.0
	if input.length_squared() == 0.0:
		return Vector3.ZERO
	input = input.normalized()
	var basis := _camera_ground_basis()
	return (basis["right"] * input.x + basis["forward"] * input.y).normalized()


func _camera_ground_basis() -> Dictionary:
	var forward := Vector3(0.0, 0.0, -1.0)
	var right := Vector3(1.0, 0.0, 0.0)
	var controller := get_node_or_null(camera_controller_path)
	if controller != null:
		if controller.has_method("camera_forward_flat"):
			var camera_forward = controller.call("camera_forward_flat")
			if camera_forward is Vector3:
				forward = camera_forward
		if controller.has_method("camera_right_flat"):
			var camera_right = controller.call("camera_right_flat")
			if camera_right is Vector3:
				right = camera_right
	return {"forward": forward.normalized(), "right": right.normalized()}


func _polyline_to_godot(polyline: Array) -> Array[Vector3]:
	var points: Array[Vector3] = []
	for point in polyline:
		points.append(PlanCoordinates.point3(point))
	return points
