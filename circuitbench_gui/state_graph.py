"""Render observed digital states as a self-contained SVG graph."""

from collections import defaultdict
from html import escape
from math import hypot
from textwrap import wrap


def render_state_graph(signals, states, edges, first, colors, *, heading=True, stored=True):
    """Draw the observed path in chronological reading order with routed branches."""
    paper, sheet, ink, muted, accent = (colors[k] for k in ("panel", "sheet", "ink", "mute", "highlight"))
    order = {state: i for i, state in enumerate(states)}
    if not states:
        raise ValueError("A state graph needs at least one observed state.")
    columns = min(3, len(states))
    rows = (len(states) + columns - 1) // columns
    node_width, gap, left = 214, 128, 78
    board_right = left + columns * node_width + (columns - 1) * gap
    positions = {}
    values = {}
    row_heights = [106] * rows
    for state, index in order.items():
        row, column = divmod(index, columns)
        if row % 2:
            column = columns - column - 1
        positions[state] = row, column
        values[state] = wrap(" / ".join(state), width=25)
        row_heights[row] = max(row_heights[row], 90 + 16 * len(values[state]))

    signal_lines = wrap(", ".join(signals), width=max(20, min(95, (board_right - 65)//9)))
    lanes = defaultdict(int)
    routes = []
    cross_count = 0

    def lane(row):
        lanes[row] += 1
        return lanes[row]

    for (source, target), count in edges.items():
        source_row, source_col = positions[source]
        target_row, target_col = positions[target]
        consecutive = order[target] == order[source] + 1
        if consecutive and source_row == target_row:
            routes.append(("horizontal", source, target, count, 0, 0, 0))
        elif consecutive and source_col == target_col:
            routes.append(("vertical", source, target, count, 0, 0, 0))
        elif source_row == target_row:
            routes.append(("arc", source, target, count, lane(source_row), 0, 0))
        else:
            cross_count += 1
            routes.append(("rail", source, target, count, lane(source_row), lane(target_row), cross_count))

    y = 117 + 18 * len(signal_lines) if heading else 46
    tops = []
    for row in range(rows):
        y += 32 * lanes[row]
        tops.append(y)
        y += row_heights[row] + 74
    width = board_right + max(48, 54 + cross_count * 14 if cross_count else 48)
    height = y - 15

    def text(value, x, y, *, size=13, fill=ink, align="start", mono=False, bold=False):
        family = ' font-family="Courier New"' if mono else ""
        weight = ' font-weight="bold"' if bold else ""
        return (f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" '
                f'text-anchor="{align}"{family}{weight}>{escape(str(value))}</text>')

    def arrow(end, previous, color):
        x, y = end
        dx, dy = x-previous[0], y-previous[1]
        length = hypot(dx, dy)
        dx, dy = dx/length, dy/length
        ax, ay = x-10*dx, y-10*dy
        return (f'<polygon points="{x},{y} {ax+4*dy:.2f},{ay-4*dx:.2f} '
                f'{ax-4*dy:.2f},{ay+4*dx:.2f}" fill="{color}"/>')

    def box(state):
        row, col = positions[state]
        return left + col*(node_width+gap), tops[row], row_heights[row]

    def stamp(time):
        for scale, suffix in ((1e12, "s"), (1e9, "ms"), (1e6, "µs"), (1e3, "ns")):
            if abs(time) >= scale:
                return f"{time/scale:.4g} {suffix}"
        return f"{time:g} ps"

    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
        'font-family="Arial" role="img">',
        '<title>Observed state machine</title>' if stored else '<title>Observed signal combinations</title>',
        '<desc>Graph of known states and transitions from one digital simulation run.</desc>',
        f'<rect width="{width}" height="{height}" fill="{paper}"/>',
        f'<path d="{" ".join(f"M0 {row}H{width}" for row in range(12,height,24))}" '
        f'stroke="{muted}" stroke-opacity=".14" stroke-width="1.5" stroke-linecap="round" '
        'stroke-dasharray=".1 23.9"/>',
    ]
    if heading:
        svg.extend([
            text("Observed state machine" if stored else "Observed signal combinations", 28, 38, size=23, bold=True),
            text(f"{len(states)} {'states' if stored else 'combinations'} · {len(edges)} transitions · observed in this run", 28, 63, fill=muted),
        ])
        for i, line in enumerate(signal_lines):
            svg.append(text(("State signals: " if i == 0 else "") + line, 28, 85 + 18*i, fill=muted, mono=True))

    first_state = next(iter(states))
    sx, sy, sh = box(first_state)
    mid = sy+sh/2
    svg.append(f'<circle cx="36" cy="{mid}" r="6" fill="{accent}"/>')
    svg.append(f'<path d="M44 {mid}H{sx}" stroke="{accent}" stroke-width="2"/>')
    svg.append(arrow((sx, mid), (44, mid), accent))

    for kind, source, target, count, lane_a, lane_b, rail in routes:
        ax, ay, ah = box(source)
        bx, by, bh = box(target)
        backward = order[target] < order[source]
        line_color = muted if backward else ink
        dash = ' stroke-dasharray="6 5"' if backward else ""
        if kind == "horizontal":
            start = (ax+node_width if bx > ax else ax, ay+ah/2)
            end = (bx if bx > ax else bx+node_width, by+bh/2)
            prev = start
            path = f"M{start[0]} {start[1]}H{end[0]}"
            lx, ly = (start[0]+end[0])/2, start[1]-9
        elif kind == "vertical":
            start = (ax+node_width/2, ay+ah)
            end = (bx+node_width/2, by)
            prev = start
            path = f"M{start[0]} {start[1]}V{end[1]}"
            lx, ly = start[0]+46, (start[1]+end[1])/2+3
        elif kind == "arc":
            start = (ax+node_width*.58, ay)
            end = (bx+node_width*.42, by)
            top = ay-32*lane_a
            prev = end[0], top
            path = f"M{start[0]} {ay}C{start[0]} {top} {end[0]} {top} {end[0]} {by}"
            lx, ly = (start[0]+end[0])/2, ay-(ay-top)*.75-8
        else:
            start = (ax+node_width*.7, ay)
            end = (bx+node_width*.3, by)
            out_y, in_y = ay-32*lane_a, by-32*lane_b
            bend = board_right+20+rail*14
            prev = end[0], in_y
            path = f"M{start[0]} {ay}V{out_y}H{bend}V{in_y}H{end[0]}V{by}"
            lx, ly = start[0]+54, out_y-6
        time = first[source, target]
        value = f"×{count} · {stamp(time)}"
        svg.append(f'<g><title>S{order[source]} to S{order[target]}: {count} occurrences; first at {time} ps</title>'
                   f'<path d="{path}" fill="none" stroke="{line_color}" stroke-width="1.6"{dash}/>'
                   f'{arrow(end, prev, line_color)}'
                   f'<rect x="{lx-3.4*len(value)-3}" y="{ly-12}" width="{6.8*len(value)+6}" height="15" fill="{paper}"/>'
                   f'{text(value, lx, ly, size=11, fill=muted, align="middle", mono=True)}</g>')

    for state, index in order.items():
        x, y, h = box(state)
        cx = x+node_width/2
        stroke = accent if index == 0 else muted
        time = states[state]
        svg.append(f'<g><title>S{index}: {escape(" / ".join(state))}; first observed at {time} ps</title>'
                   f'<rect x="{x}" y="{y}" width="{node_width}" height="{h}" rx="10" fill="{sheet}"'
                   f' stroke="{stroke}" stroke-width="{2 if index == 0 else 1.3}"/>')
        svg.append(text(f"S{index}", cx, y+33, size=22, align="middle", bold=True))
        for i, line in enumerate(values[state]):
            svg.append(text(line, cx, y+56+16*i, align="middle", mono=True))
        svg.append(text(f"First seen · {stamp(time)}", cx, y+h-17, size=12, fill=muted, align="middle"))
        svg.append("</g>")
    return "\n".join(svg) + "\n</svg>\n"
