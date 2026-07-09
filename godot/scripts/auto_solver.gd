class_name AutoSolver
extends Node

const MazeInputActions = preload("res://scripts/input_actions.gd")

const MODE_MANUAL := "manual"
const MODE_AUTO := "auto"
const AUTO_SPEED_MULTIPLIERS := [1.0, 1.5, 2.0, 3.0, 4.0, 6.0]

@export var player_path: NodePath

var _mode := MODE_MANUAL
var _pending_mode := ""
var _pending_reset_to_start := false
var _auto_speed_index := 0
var _solution_path: Array[String] = []
var _solution_index: Dictionary = {}
var _end_node := ""
var _plan_queue: Array[String] = []
var _plan_cursor := 0


func _ready() -> void:
	name = "AutoSolver"
	_apply_mode(MODE_MANUAL)


func set_walk_graph(walk_graph: Dictionary) -> void:
	_solution_path.clear()
	_solution_index.clear()
	var solution_nodes: Array = walk_graph.get("solution_path", [])
	for index in range(solution_nodes.size()):
		var node_id := str(solution_nodes[index])
		_solution_path.append(node_id)
		_solution_index[node_id] = index
	_end_node = str(walk_graph.get("end_node", ""))
	if _end_node == "" and not _solution_path.is_empty():
		_end_node = _solution_path[-1]
	_clear_plan()


func _unhandled_input(event: InputEvent) -> void:
	if event.is_action_pressed(MazeInputActions.AUTO_SOLVE_TOGGLE):
		_toggle_mode()
		get_viewport().set_input_as_handled()
	elif event.is_action_pressed(MazeInputActions.AUTO_SPEED_DOWN):
		_adjust_auto_speed(-1)
		get_viewport().set_input_as_handled()
	elif event.is_action_pressed(MazeInputActions.AUTO_SPEED_UP):
		_adjust_auto_speed(1)
		get_viewport().set_input_as_handled()
	elif event.is_action_pressed(MazeInputActions.RESET_TO_START):
		_request_reset_to_start()
		get_viewport().set_input_as_handled()


func _process(_delta: float) -> void:
	var player := _player()
	if player == null:
		return
	if not player.is_moving() and _pending_mode != "":
		_apply_mode(_pending_mode)
		_pending_mode = ""
	if not player.is_moving() and _pending_reset_to_start:
		_reset_player_to_start(player)
	if _mode != MODE_AUTO:
		return
	if player.is_moving():
		return
	if player.current_node_id() == _end_node:
		_apply_mode(MODE_MANUAL)
		return
	_step_auto(player)


func _toggle_mode() -> void:
	if _mode == MODE_AUTO or _pending_mode == MODE_AUTO:
		_request_manual_mode()
	else:
		_request_auto_mode()


func _request_manual_mode() -> void:
	_clear_plan()
	_pending_reset_to_start = false
	var player := _player()
	if player != null and player.is_moving():
		_pending_mode = MODE_MANUAL
	else:
		_apply_mode(MODE_MANUAL)


func _request_auto_mode() -> void:
	var player := _player()
	if player == null:
		return
	_pending_reset_to_start = false
	if player.is_moving():
		_pending_mode = MODE_AUTO
	else:
		_apply_mode(MODE_AUTO)


func _apply_mode(mode: String) -> void:
	var player := _player()
	if player == null:
		_mode = mode
		return
	if mode == MODE_AUTO:
		var plan := _build_plan(player)
		if plan.is_empty():
			_mode = MODE_MANUAL
			player.set_manual_input_enabled(true)
			player.set_speed_multiplier(1.0)
			_clear_plan()
			return
		_mode = MODE_AUTO
		player.set_manual_input_enabled(false)
		player.set_speed_multiplier(_auto_speed_multiplier())
		_set_plan(plan)
	else:
		_mode = MODE_MANUAL
		player.set_manual_input_enabled(true)
		player.set_speed_multiplier(1.0)
		_clear_plan()


func _step_auto(player: PlayerController) -> void:
	_advance_plan_past(player.current_node_id())
	if _plan_done():
		_set_plan(_build_plan(player))
	if _plan_done():
		_apply_mode(MODE_MANUAL)
		return
	var next_node := _next_plan_node()
	if not player.move_to_neighbor(next_node):
		_clear_plan()
		_apply_mode(MODE_MANUAL)


func _build_plan(player: PlayerController) -> Array[String]:
	if _solution_path.is_empty():
		return []
	var route: Array[String] = player.explored_route()
	if route.is_empty():
		return []
	var join_route_index := _last_solution_route_index(route)
	if join_route_index < 0:
		return []
	var join_node := route[join_route_index]
	var queue: Array[String] = []
	for index in range(route.size() - 2, join_route_index - 1, -1):
		queue.append(route[index])
	var solution_start_index := int(_solution_index[join_node]) + 1
	for index in range(solution_start_index, _solution_path.size()):
		queue.append(_solution_path[index])
	return queue


func _last_solution_route_index(route: Array[String]) -> int:
	for index in range(route.size() - 1, -1, -1):
		if _solution_index.has(route[index]):
			return index
	return -1


func _set_plan(plan: Array[String]) -> void:
	_plan_queue = plan
	_plan_cursor = 0


func _request_reset_to_start() -> void:
	if _mode != MODE_MANUAL or _pending_mode != "":
		return
	var player := _player()
	if player == null:
		return
	if player.is_moving():
		_pending_reset_to_start = true
	else:
		_reset_player_to_start(player)


func _reset_player_to_start(player: PlayerController) -> void:
	_pending_reset_to_start = false
	player.reset_to_start()


func _adjust_auto_speed(delta: int) -> void:
	_auto_speed_index = clampi(_auto_speed_index + delta, 0, AUTO_SPEED_MULTIPLIERS.size() - 1)
	var player := _player()
	if player != null and _mode == MODE_AUTO:
		player.set_speed_multiplier(_auto_speed_multiplier())


func _auto_speed_multiplier() -> float:
	return float(AUTO_SPEED_MULTIPLIERS[_auto_speed_index])


func _clear_plan() -> void:
	_plan_queue.clear()
	_plan_cursor = 0


func _plan_done() -> bool:
	return _plan_cursor >= _plan_queue.size()


func _advance_plan_past(node_id: String) -> void:
	while not _plan_done() and _plan_queue[_plan_cursor] == node_id:
		_plan_cursor += 1


func _next_plan_node() -> String:
	if _plan_done():
		return ""
	var node_id := _plan_queue[_plan_cursor]
	_plan_cursor += 1
	return node_id


func _player() -> PlayerController:
	return get_node_or_null(player_path) as PlayerController
