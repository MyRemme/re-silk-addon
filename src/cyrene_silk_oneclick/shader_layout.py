"""Layout and simplify only newly generated RE Silk shader trees."""
from collections import defaultdict


def align_inputs(tree, sources):
    """Keep parallel cables in socket order. Never reorder the public preset."""
    # Each branch consumes a subset of its upstream nodes' outputs. Group
    # controls occupy a separate local input node above the other sources.
    upstream = list(dict.fromkeys(s.node for s in sources))
    upstream.sort(key=lambda n: n.type != "GROUP_INPUT")
    ordered = [sources[s] for node in upstream for s in node.outputs if s in sources]
    if hasattr(tree, "interface"):
        interface = tree.interface
        ports = {p.name: p for p in interface.items_tree if p.in_out == "INPUT"}
        offset = len(interface.items_tree) - len(ports)
        for index, name in enumerate(ordered, offset):
            if ports[name].position != index:
                interface.move(ports[name], index)
    else:
        for index, name in enumerate(ordered):
            current = tree.inputs.find(name)
            if current != index:
                tree.inputs.move(current, index)


def _prune(tree):
    incoming = defaultdict(list)
    for link in tree.links:
        incoming[link.to_node].append(link.from_node)
    pending = [n for n in tree.nodes if n.type == "GROUP_OUTPUT"]
    keep = set()
    while pending:
        node = pending.pop()
        if node not in keep:
            keep.add(node)
            pending.extend(incoming[node])
    for node in list(tree.nodes):
        if node not in keep:
            tree.nodes.remove(node)


def _local_inputs(tree, depth):
    """Place controls at their point of use, keeping the public socket order intact."""
    buckets = defaultdict(list)
    for link in tree.links:
        if link.from_node.type == "GROUP_INPUT":
            target = link.to_node
            level = depth[target]
            if target.type != "GROUP":
                level = 1 + (level - 1) // 5 * 5
            buckets[level, target if target.type == "GROUP" else None].append(link)
    for index, ((level, _), links) in enumerate(buckets.items()):
        source = tree.nodes.new("NodeGroupInput") if index else links[0].from_node
        depth[source] = level - 1
        if index:
            for link in links:
                tree.links.new(source.outputs[link.from_socket.name], link.to_socket)


def layout(tree):
    _prune(tree)
    predecessors = defaultdict(list)
    for link in tree.links:
        predecessors[link.to_node].append(link.from_node)
    depth = {}

    def level(node):
        if node not in depth:
            depth[node] = 1 + max((level(n) for n in predecessors[node]), default=-1)
        return depth[node]

    for node in tree.nodes:
        level(node)
    _local_inputs(tree, depth)
    # Walk backwards from the output. Keep related branches adjacent in each
    # column, with the controls close to the group that consumes them.
    parents = defaultdict(list)
    for link in tree.links:
        parents[link.to_node].append(link.from_node)
    columns = defaultdict(list)
    visited = set()

    def place(node):
        if node in visited:
            return
        visited.add(node)
        columns[depth[node]].append(node)
        for source in parents[node]:
            place(source)

    place(next(n for n in tree.nodes if n.type == "GROUP_OUTPUT"))
    x = 0
    for level_id in sorted(columns):
        nodes = columns[level_id]
        heights = []
        for n in nodes:
            n.select = False
            if n.type in {"GROUP", "GROUP_INPUT", "GROUP_OUTPUT"}:
                n.width = 230
                for socket in (*n.inputs, *n.outputs):
                    socket.hide = not socket.is_linked
                heights.append(124 + 26 * sum(s.is_linked for s in (*n.inputs, *n.outputs)))
            elif n.type in {"MATH", "VECT_MATH", "MAP_RANGE", "CLAMP", "MIX", "MIX_SHADER"}:
                n.hide = True
                n.width = 158
                heights.append(90)
            else:
                n.width = 200
                heights.append(830 if n.type == "BSDF_PRINCIPLED" else 490)
        y = sum(heights) / 2
        for node, height in zip(nodes, heights):
            node.location = (x, y)
            y -= height
        x += max(n.width for n in nodes) + 88

