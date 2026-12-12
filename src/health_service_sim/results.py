"""What a finished simulation returns."""

import base64
import csv
import html
import statistics
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path

import matplotlib.dates as mdates
import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure


class Results:
    """Clock, model objects, and the entities that left the pathway.

    :func:`health_service_sim.runner.run` returns one of these. Times stored
    on entities are minutes from ``start``. :meth:`at` converts those minutes
    back to a datetime.

    Parameters
    ----------
    start : datetime
        Date and time of simulation minute 0.
    until_minutes : float
        Length of the run, in minutes after ``start``.
    seed : int
        Seed passed to ``random.seed`` before the model was built.
    processes : sequence of Process
        Pathway steps from the :class:`~health_service_sim.runner.Setup`.
    resources : sequence of BaseResource
        Staff and equipment from that setup.
    generators : sequence of Generator
        Arrival processes from that setup.

    Attributes
    ----------
    start : datetime
        Date and time of simulation minute 0.
    until : datetime
        Date and time the run stopped.
    seed : int
        Random seed used for the run.
    processes : list of Process
        Pathway steps.
    resources : list of BaseResource
        Staff and equipment.
    generators : list of Generator
        Arrival processes.
    files : list of pathlib.Path
        CSV files written for this run.
    kpis : dict or None
        Summaries stored by :meth:`report_kpis` and :meth:`report_utilisation`.
        ``None`` before either is called.
    chart : matplotlib.figure.Figure or None
        Length-of-stay chart from the latest :meth:`report_kpis` call.
    exited : list of dict
        Entities that left the pathway. Each dict has ``entity``, ``process``,
        ``exit_time``, ``exit_at``, and ``length_of_stay``.

    See Also
    --------
    KpiReport
    """

    def __init__(self, start, until_minutes, seed, processes, resources, generators):
        self.start = start
        self.until = self.at(until_minutes)
        self.seed = seed
        self.processes = list(processes)
        self.resources = list(resources)
        self.generators = list(generators)
        self.files = []
        self.kpis = None
        self.chart = None
        self.exited = []
        for process in self.processes:
            for item in getattr(process, "exited", []):
                exit_time = item["exit_time"]
                entity = item["entity"]
                arrival = getattr(entity, "arrival_time", None)
                self.exited.append({
                    "entity": entity,
                    "process": process.process_name,
                    "exit_time": exit_time,
                    "exit_at": self.at(exit_time),
                    "length_of_stay": None if arrival is None else exit_time - arrival,
                })

    def at(self, minutes: float) -> datetime:
        """Datetime for a simulation time in minutes.

        Parameters
        ----------
        minutes : float
            Minutes after ``start``.

        Returns
        -------
        datetime
            ``start`` plus ``minutes``.
        """
        return self.start + timedelta(minutes=float(minutes))

    def write_entity_times(self, directory) -> Path:
        """Write one row per entity per process: id, entry time, and exit time.

        Entry is when the entity reached that process. Exit is when the
        process finished it. The file is also appended to ``files``.

        Parameters
        ----------
        directory : path-like
            Folder for ``entity_process_times.csv``. Created if it is missing.

        Returns
        -------
        pathlib.Path
            Path of the written CSV. Columns are ``entity_id``, ``process``,
            ``entry``, and ``exit``.
        """
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / "entity_process_times.csv"
        rows = []
        for process in self.processes:
            for visit in getattr(process, "completed", []):
                for entity, arrived in zip(visit["entities"], visit["arrived"]):
                    rows.append((
                        getattr(entity, "id", ""),
                        visit["process"],
                        format_timestamp(self.at(arrived)),
                        format_timestamp(self.at(visit["finished"])),
                        arrived,
                    ))
        rows.sort(key=lambda row: (str(row[0]), row[4], row[1]))
        with path.open("w", newline="") as output:
            writer = csv.writer(output)
            writer.writerow(["entity_id", "process", "entry", "exit"])
            writer.writerows(row[:4] for row in rows)
        self.files.append(path)
        return path

    def write_resource_times(self, directory) -> Path:
        """Write one row each time capacity was granted and then released.

        ``amount`` is the capacity held. A hold still open when the run stops
        is written as released at the simulation end. Equipment writes one
        row per batch, because one batch occupies one unit of capacity. The
        file is also appended to ``files``.

        Parameters
        ----------
        directory : path-like
            Folder for ``resource_usage_times.csv``. Created if it is missing.

        Returns
        -------
        pathlib.Path
            Path of the written CSV. Columns are ``resource``, ``capacity``,
            ``amount``, ``granted``, and ``released``.
        """
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / "resource_usage_times.csv"
        horizon = _minutes_between(self.start, self.until)
        rows = []
        for resource in self.resources:
            for interval in resource.occupancy():
                granted = float(interval["granted_at"])
                released = horizon if interval["released_at"] is None else float(interval["released_at"])
                granted = min(max(granted, 0.0), horizon)
                released = min(max(released, granted), horizon)
                rows.append((
                    resource.name,
                    float(resource.capacity),
                    float(interval["amount"]),
                    format_timestamp(self.at(granted)),
                    format_timestamp(self.at(released)),
                    granted,
                ))
        rows.sort(key=lambda row: (str(row[0]), row[5]))
        with path.open("w", newline="") as output:
            writer = csv.writer(output)
            writer.writerow(["resource", "capacity", "amount", "granted", "released"])
            writer.writerows(row[:5] for row in rows)
        self.files.append(path)
        return path

    def report_kpis(self, path, window: int = 10, waiting_time_graph: bool = False) -> "KpiReport":
        """Read an entity-process CSV and report length of stay and waiting times.

        ``path`` is the file returned by ``write_entity_times``. Length of
        stay, the pathway turnaround time, is the minutes from an entity's
        earliest entry to its latest exit. Waiting time for a process is the
        minutes from that visit's entry to its exit, so it includes queueing
        and the service itself. Each KPI is the median, the interquartile
        range (third quartile minus first quartile), the minimum, and the
        maximum. Quartiles use the inclusive method. The figures are printed
        as a table.

        A trailing moving average of ``window`` entities is calculated for
        length of stay and for each process waiting time, in exit-time order.
        The chart is length of stay. Pass ``waiting_time_graph=True`` to add
        a second panel for waiting time. In a notebook, the return value
        shows the table and the chart. The summary is also stored on ``kpis``.

        Parameters
        ----------
        path : path-like
            CSV written by :meth:`write_entity_times`.
        window : int, optional
            Entities in the trailing moving average. Default is 10. The first
            entities use a shorter window.
        waiting_time_graph : bool, optional
            Add a waiting-time panel. Default is ``False``.

        Returns
        -------
        KpiReport
            Table, summary, and chart.
        """
        window = _checked_window(window)
        rows = _read_entity_times(path)
        stay_points = []
        first_seen = {}
        wait_points = {}
        for row in rows:
            span = first_seen.get(row["entity_id"])
            if span is None:
                first_seen[row["entity_id"]] = [row["entry"], row["exit"]]
            else:
                span[0] = min(span[0], row["entry"])
                span[1] = max(span[1], row["exit"])
            minutes = _minutes_between(row["entry"], row["exit"])
            wait_points.setdefault(row["process"], []).append((row["exit"], minutes))
        for start, end in first_seen.values():
            stay_points.append((end, _minutes_between(start, end)))
        stay_points.sort(key=lambda point: point[0])
        for points in wait_points.values():
            points.sort(key=lambda point: point[0])
        stay_values = [value for _, value in stay_points]
        moving = {
            "window": window,
            "length_of_stay": _moving_average(stay_values, window),
            "waiting_times": {
                name: _moving_average([value for _, value in points], window)
                for name, points in wait_points.items()
            },
        }
        summary = {
            "length_of_stay": _kpi_summary(stay_values),
            "waiting_times": {
                name: _kpi_summary([value for _, value in points])
                for name, points in wait_points.items()
            },
            "moving_averages": moving,
        }
        if not isinstance(waiting_time_graph, bool):
            raise TypeError("waiting_time_graph must be a bool")
        figure = _kpi_chart(
            stay_points,
            moving,
            wait_points if waiting_time_graph else {},
        )
        report = KpiReport(summary, _kpi_report_text(summary), figure)
        self._store_kpis(summary)
        self.chart = figure
        if not _in_notebook():
            print(report.text)
        return report

    def report_utilisation(self, path) -> dict:
        """Read a resource-usage CSV and report each resource's utilisation.

        ``path`` is the file returned by ``write_resource_times``. Utilisation
        is the percentage of capacity in use from the simulation start until
        it ends: busy amount-minutes divided by capacity times that length.
        A resource on this result with no rows was idle. The summary is stored
        on ``kpis`` under ``utilisation`` and printed.

        Parameters
        ----------
        path : path-like
            CSV written by :meth:`write_resource_times`.

        Returns
        -------
        dict
            One entry per resource. Each value has ``capacity``,
            ``busy_minutes``, ``available_minutes``, and ``utilisation``
            as a percentage of the full simulation length.
        """
        horizon = _minutes_between(self.start, self.until)
        if horizon <= 0:
            raise ValueError("utilisation needs a simulation that ends after it starts")
        rows = _read_resource_times(path)
        usage = {}
        for resource in self.resources:
            usage[resource.name] = {
                "capacity": float(resource.capacity),
                "busy_minutes": 0.0,
                "seen_in_csv": False,
            }
        for row in rows:
            entry = usage.get(row["resource"])
            if entry is None:
                entry = {
                    "capacity": row["capacity"],
                    "busy_minutes": 0.0,
                    "seen_in_csv": True,
                }
                usage[row["resource"]] = entry
            elif not entry["seen_in_csv"]:
                entry["capacity"] = row["capacity"]
                entry["seen_in_csv"] = True
            elif entry["capacity"] != row["capacity"]:
                raise ValueError(
                    f"{row['resource']} has more than one capacity in the CSV"
                )
            held = _minutes_between(row["granted"], row["released"])
            entry["busy_minutes"] += row["amount"] * held
        summary = {}
        for name, entry in usage.items():
            available = entry["capacity"] * horizon
            if available <= 0:
                raise ValueError(f"{name} needs a positive capacity")
            summary[name] = {
                "capacity": entry["capacity"],
                "busy_minutes": entry["busy_minutes"],
                "available_minutes": available,
                "utilisation": 100.0 * entry["busy_minutes"] / available,
            }
        self._store_kpis({"utilisation": summary})
        _print_utilisation(summary)
        return summary

    def _store_kpis(self, summary: dict):
        if self.kpis is None:
            self.kpis = {}
        self.kpis.update(summary)


def format_timestamp(moment: datetime) -> str:
    """Format a datetime as day/month/year and time of day.

    Parameters
    ----------
    moment : datetime
        Instant to write.

    Returns
    -------
    str
        ``dd/mm/YYYY HH:MM:SS``, with a fractional second when ``moment``
        has one.
    """
    text = moment.strftime("%d/%m/%Y %H:%M:%S")
    if moment.microsecond:
        text += f".{moment.microsecond:06d}".rstrip("0")
    return text


def parse_timestamp(text: str) -> datetime:
    """Read a datetime written by :func:`format_timestamp`.

    Parameters
    ----------
    text : str
        Timestamp in ``dd/mm/YYYY HH:MM:SS`` form.

    Returns
    -------
    datetime
        The parsed instant.
    """
    try:
        if "." in text:
            return datetime.strptime(text, "%d/%m/%Y %H:%M:%S.%f")
        return datetime.strptime(text, "%d/%m/%Y %H:%M:%S")
    except ValueError as error:
        raise ValueError(f"could not read timestamp {text!r}") from error


_ENTITY_TIME_COLUMNS = ["entity_id", "process", "entry", "exit"]
_RESOURCE_TIME_COLUMNS = ["resource", "capacity", "amount", "granted", "released"]


def _read_entity_times(path):
    path = Path(path)
    with path.open(newline="") as source:
        reader = csv.DictReader(source)
        header = list(reader.fieldnames or [])
        if header != _ENTITY_TIME_COLUMNS:
            raise ValueError(
                "entity process times CSV must have columns "
                + ", ".join(_ENTITY_TIME_COLUMNS)
            )
        rows = []
        for line_number, record in enumerate(reader, start=2):
            entry = parse_timestamp(record["entry"])
            exit_at = parse_timestamp(record["exit"])
            if exit_at < entry:
                raise ValueError(
                    f"row {line_number}: exit is before entry for entity "
                    f"{record['entity_id']} at {record['process']}"
                )
            rows.append({
                "entity_id": record["entity_id"],
                "process": record["process"],
                "entry": entry,
                "exit": exit_at,
            })
    return rows


def _read_resource_times(path):
    path = Path(path)
    with path.open(newline="") as source:
        reader = csv.DictReader(source)
        header = list(reader.fieldnames or [])
        if header != _RESOURCE_TIME_COLUMNS:
            raise ValueError(
                "resource usage CSV must have columns "
                + ", ".join(_RESOURCE_TIME_COLUMNS)
            )
        rows = []
        for line_number, record in enumerate(reader, start=2):
            try:
                capacity = float(record["capacity"])
                amount = float(record["amount"])
            except (TypeError, ValueError) as error:
                raise ValueError(
                    f"row {line_number}: capacity and amount must be numbers"
                ) from error
            if capacity <= 0 or amount < 0:
                raise ValueError(
                    f"row {line_number}: capacity must be positive and amount "
                    "must be zero or positive"
                )
            granted = parse_timestamp(record["granted"])
            released = parse_timestamp(record["released"])
            if released < granted:
                raise ValueError(
                    f"row {line_number}: released is before granted for "
                    f"{record['resource']}"
                )
            rows.append({
                "resource": record["resource"],
                "capacity": capacity,
                "amount": amount,
                "granted": granted,
                "released": released,
            })
    return rows


def _minutes_between(start: datetime, end: datetime) -> float:
    return (end - start).total_seconds() / 60


def _kpi_summary(values) -> dict:
    """Median, inclusive quartiles, IQR, minimum, and maximum."""
    count = len(values)
    if count == 0:
        return {
            "n": 0,
            "median": None,
            "q1": None,
            "q3": None,
            "iqr": None,
            "min": None,
            "max": None,
        }
    ordered = sorted(float(value) for value in values)
    if count == 1:
        q1 = q3 = ordered[0]
    else:
        q1, _, q3 = statistics.quantiles(ordered, n=4, method="inclusive")
    q1 = float(q1)
    q3 = float(q3)
    return {
        "n": count,
        "median": float(statistics.median(ordered)),
        "q1": q1,
        "q3": q3,
        "iqr": q3 - q1,
        "min": ordered[0],
        "max": ordered[-1],
    }


def _format_minutes(value) -> str:
    if value is None:
        return "n/a"
    return f"{float(value):.4f}".rstrip("0").rstrip(".")


_KPI_HEADERS = ["KPI", "n", "median", "IQR", "Q1", "Q3", "min", "max"]


def _kpi_rows(summary: dict) -> list[tuple[str, dict]]:
    rows = [("Length of stay (minutes)", summary["length_of_stay"])]
    waiting = summary["waiting_times"]
    if not waiting:
        rows.append(("no completed process visits", {
            "n": 0,
            "median": None,
            "q1": None,
            "q3": None,
            "iqr": None,
            "min": None,
            "max": None,
        }))
    else:
        rows.extend(waiting.items())
    return rows


def _kpi_cells(stats: dict) -> list[str]:
    return [
        str(stats["n"]),
        _format_minutes(stats["median"]),
        _format_minutes(stats["iqr"]),
        _format_minutes(stats["q1"]),
        _format_minutes(stats["q3"]),
        _format_minutes(stats["min"]),
        _format_minutes(stats["max"]),
    ]


def _kpi_report_text(summary: dict) -> str:
    body = [[label, *_kpi_cells(stats)] for label, stats in _kpi_rows(summary)]
    widths = [
        max(len(_KPI_HEADERS[column]), *(len(row[column]) for row in body))
        for column in range(len(_KPI_HEADERS))
    ]

    def format_row(row):
        cells = [row[0].ljust(widths[0])]
        cells.extend(row[column].rjust(widths[column]) for column in range(1, len(row)))
        return "  ".join(cells)

    lines = [
        format_row(_KPI_HEADERS),
        "  ".join("-" * width for width in widths),
        *(format_row(row) for row in body),
        "",
        f"Moving average window: {summary['moving_averages']['window']} entities",
    ]
    return "\n".join(lines)


def _kpi_report_html(summary: dict) -> str:
    header = "".join(
        f"<th style=\"text-align:{'left' if name == 'KPI' else 'right'}\">{html.escape(name)}</th>"
        for name in _KPI_HEADERS
    )
    body = []
    for label, stats in _kpi_rows(summary):
        cells = "".join(
            f"<td style=\"text-align:{'left' if index == 0 else 'right'}\">{html.escape(value)}</td>"
            for index, value in enumerate([label, *_kpi_cells(stats)])
        )
        body.append(f"<tr>{cells}</tr>")
    window = summary["moving_averages"]["window"]
    return (
        "<table>"
        f"<thead><tr>{header}</tr></thead>"
        f"<tbody>{''.join(body)}</tbody>"
        "</table>"
        f"<p>Moving average window: {window} entities</p>"
    )


def _checked_window(window: int) -> int:
    if isinstance(window, bool) or not isinstance(window, int) or window <= 0:
        raise ValueError("window must be a positive integer")
    return window


def _moving_average(values, window: int) -> list[float]:
    """Trailing mean of the last ``window`` values, using fewer at the start."""
    averages = []
    for index in range(len(values)):
        chunk = values[max(0, index + 1 - window):index + 1]
        averages.append(sum(chunk) / len(chunk))
    return averages


_SERIES_COLOR = "#8FB4DC"
_AVERAGE_COLOR = "#F0A04A"
_PROCESS_COLORS = ("#8FB4DC", "#7DCEA0", "#E6A0A0", "#7FCDCD", "#C3A6D4")


def _kpi_chart(stay_points, moving, wait_points) -> Figure:
    """Length of stay with its rolling mean, then waiting time by process."""
    window = moving["window"]
    panels = 2 if wait_points else 1
    figure = Figure(figsize=(10, 4.4 * panels), layout="constrained")
    figure.patch.set_facecolor("white")
    FigureCanvasAgg(figure)
    stay_axis = figure.add_subplot(panels, 1, 1)
    _plot_minutes(
        stay_axis,
        stay_points,
        moving["length_of_stay"],
        "Length of stay",
        f"{window}-entity rolling mean",
        _SERIES_COLOR,
        average_color=_AVERAGE_COLOR,
    )
    _finish_axis(stay_axis, "Length of stay", None if wait_points else "Exit time")
    if not wait_points:
        return figure
    wait_axis = figure.add_subplot(panels, 1, 2)
    for index, (name, points) in enumerate(wait_points.items()):
        color = _PROCESS_COLORS[index % len(_PROCESS_COLORS)]
        _plot_minutes(
            wait_axis,
            points,
            moving["waiting_times"][name],
            name,
            f"{name} rolling mean ({window})",
            color,
            average_color=_deepen(color),
        )
    _finish_axis(wait_axis, "Waiting time", "Exit time")
    return figure


def _plot_minutes(
    axis, points, average, series_label, average_label, color, average_color,
):
    """Thin raw line and a smooth rolling mean, in minutes."""
    if not points:
        axis.text(
            0.5, 0.5, "No completed entities", ha="center", va="center", transform=axis.transAxes,
        )
        axis.set_xticks([])
        return
    times = [moment for moment, _ in points]
    values = [value for _, value in points]
    if len(points) < 3:
        axis.plot(
            times, values, color=color, linewidth=1.2, marker="o", markersize=3.5, label=series_label,
        )
        axis.plot(
            times, average, color=average_color, linewidth=2.2, marker="o", markersize=3.5,
            label=average_label,
        )
        return
    axis.plot(times, values, color=color, linewidth=0.9, alpha=0.95, label=series_label, zorder=2)
    smooth_times, smooth_values = _smooth_series(times, average)
    axis.plot(
        smooth_times, smooth_values, color=average_color, linewidth=2.4, label=average_label,
        solid_capstyle="round", solid_joinstyle="round", zorder=3,
    )


def _finish_axis(axis, title: str, xlabel):
    """Grid, framed legend, and date ticks in the style of a results chart."""
    axis.set_facecolor("white")
    axis.set_title(title, fontsize=13, pad=10, color="#222222")
    axis.set_ylabel("Minutes", fontsize=11, color="#222222")
    if xlabel:
        axis.set_xlabel(xlabel, fontsize=11, color="#222222")
    else:
        axis.tick_params(axis="x", labelbottom=False)
    axis.set_axisbelow(True)
    axis.grid(True, color="#E6E6E6", linewidth=0.8)
    for spine in axis.spines.values():
        spine.set_visible(True)
        spine.set_color("#4A4A4A")
        spine.set_linewidth(0.8)
    axis.tick_params(colors="#333333", labelsize=9, width=0.6, length=3.5)
    if not axis.lines:
        return
    x_values = axis.lines[0].get_xdata()
    _format_dates(axis, _as_datetime(x_values[0]), _as_datetime(x_values[-1]))
    axis.set_ylim(bottom=0)
    axis.margins(x=0.02)
    axis.legend(
        loc="upper right",
        frameon=True,
        framealpha=1,
        edgecolor="#D0D0D0",
        fontsize=9,
        borderpad=0.6,
    )


def _as_datetime(value) -> datetime:
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    moment = mdates.num2date(float(value))
    return moment.replace(tzinfo=None)


def _format_dates(axis, start, end):
    """Horizontal date labels. Long runs use year-month, as on a results chart."""
    span_days = abs((end - start).total_seconds()) / 86400
    if span_days >= 90:
        locator = mdates.MonthLocator(interval=2 if span_days > 400 else 1)
        formatter = mdates.DateFormatter("%Y-%m")
    elif span_days >= 14:
        locator = mdates.AutoDateLocator(minticks=4, maxticks=7)
        formatter = mdates.DateFormatter("%Y-%m-%d")
    elif span_days >= 2:
        locator = mdates.DayLocator()
        formatter = mdates.DateFormatter("%d %b")
    else:
        locator = mdates.AutoDateLocator(minticks=3, maxticks=6)
        formatter = mdates.DateFormatter("%d %b %H:%M")
    axis.xaxis.set_major_locator(locator)
    axis.xaxis.set_major_formatter(formatter)


def _deepen(hex_color: str) -> str:
    """A stronger shade of the same colour, for the rolling-mean line."""
    channels = [int(hex_color.lstrip("#")[index:index + 2], 16) for index in (0, 2, 4)]
    darker = [max(0, int(channel * 0.72)) for channel in channels]
    return "#" + "".join(f"{channel:02x}" for channel in darker)


def _smooth_series(times, values, samples: int = 400):
    """Curve through the rolling mean. Fewer than three points stay as they are."""
    x = np.asarray(mdates.date2num(list(times)), dtype=float)
    y = np.asarray(values, dtype=float)
    for index in range(1, len(x)):
        if x[index] <= x[index - 1]:
            x[index] = x[index - 1] + 1e-8
    count = max(samples, len(x) * 12)
    x_new = np.linspace(x[0], x[-1], count)
    y_new = _pchip(x, y, x_new)
    moments = mdates.num2date(x_new)
    return [moment.replace(tzinfo=None) for moment in moments], y_new


def _pchip(x, y, x_new):
    """Monotone cubic curve. It stays between neighbouring values, without kinks."""
    slopes = np.diff(y) / np.diff(x)
    if len(y) == 2:
        derivatives = np.array([slopes[0], slopes[0]])
    else:
        derivatives = _pchip_derivatives(x, slopes)
    interval = np.clip(np.searchsorted(x, x_new, side="right") - 1, 0, len(x) - 2)
    step = x[interval + 1] - x[interval]
    t = (x_new - x[interval]) / step
    return (
        (1 + 2 * t) * (1 - t) ** 2 * y[interval]
        + t * (1 - t) ** 2 * step * derivatives[interval]
        + t ** 2 * (3 - 2 * t) * y[interval + 1]
        + t ** 2 * (t - 1) * step * derivatives[interval + 1]
    )


def _pchip_derivatives(x, slopes):
    widths = np.diff(x)
    derivatives = np.zeros(len(slopes) + 1)
    for index in range(1, len(slopes)):
        previous, current = slopes[index - 1], slopes[index]
        if previous * current <= 0:
            continue
        left, right = widths[index], widths[index - 1]
        derivatives[index] = (left + right) / (left / previous + right / current)
    derivatives[0] = _end_slope(widths[0], widths[1], slopes[0], slopes[1])
    derivatives[-1] = _end_slope(widths[-1], widths[-2], slopes[-1], slopes[-2])
    return derivatives


def _end_slope(nearest, following, nearest_slope, following_slope):
    slope = (
        (2 * nearest + following) * nearest_slope - nearest * following_slope
    ) / (nearest + following)
    if slope * nearest_slope <= 0:
        return 0.0
    if nearest_slope * following_slope < 0 and abs(slope) > abs(3 * nearest_slope):
        return 3 * nearest_slope
    return float(slope)


class KpiReport:
    """Table of pathway KPIs and the length-of-stay chart.

    :meth:`Results.report_kpis` returns one of these. In a notebook the
    returned report renders the table and the chart. In a script the table is
    printed. ``report["length_of_stay"]`` is that summary, and the same keys
    exist for ``waiting_times`` and ``moving_averages``.

    Parameters
    ----------
    summary : dict
        ``length_of_stay``, ``waiting_times``, and ``moving_averages``.
    text : str
        Plain-text table of the same figures.
    figure : matplotlib.figure.Figure
        Length-of-stay chart. A waiting-time panel is included only when
        requested.

    Attributes
    ----------
    summary : dict
        KPI numbers. Index the report with the same keys.
    text : str
        Plain-text table.
    figure : matplotlib.figure.Figure
        Chart drawn for this report.

    See Also
    --------
    Results
    """

    def __init__(self, summary: dict, text: str, figure: Figure):
        self.summary = summary
        self.text = text
        self.figure = figure

    def __getitem__(self, key):
        return self.summary[key]

    def __repr__(self) -> str:
        return self.text

    def _repr_mimebundle_(self, include=None, exclude=None, **kwargs):
        png = self._png()
        encoded = base64.b64encode(png).decode("ascii")
        page = (
            _kpi_report_html(self.summary)
            + f'<img alt="Length of stay" src="data:image/png;base64,{encoded}"/>'
        )
        return {"text/plain": self.text, "text/html": page}

    def _png(self) -> bytes:
        buffer = BytesIO()
        self.figure.savefig(buffer, format="png")
        return buffer.getvalue()


def _in_notebook() -> bool:
    try:
        from IPython import get_ipython
    except ImportError:
        return False
    shell = get_ipython()
    return shell is not None and shell.__class__.__name__ == "ZMQInteractiveShell"


def show_kpis(report: KpiReport):
    """Show a report in a notebook.

    A script has already printed the table from :meth:`Results.report_kpis`,
    so this does nothing outside a notebook.

    Parameters
    ----------
    report : KpiReport
        Report returned by :meth:`Results.report_kpis`.
    """
    if _in_notebook():
        from IPython.display import display
        display(report)


def _format_percent(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".") + "%"


def _print_utilisation(summary: dict):
    print("Resource utilisation")
    if not summary:
        print("  no resources")
        return
    for name, stats in summary.items():
        print(f"  {name}: {_format_percent(stats['utilisation'])}")
