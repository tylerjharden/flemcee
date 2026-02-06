from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Iterable


@dataclass(frozen=True)
class CuratedToolSpec:
    name: str
    doc: str
    handler: Callable[..., dict[str, Any]]


class CuratedToolkit:
    def __init__(
        self,
        call_raw: Callable[[str, list[Any], dict[str, Any]], tuple[Any, str]],
        exec_raw: Callable[[str], str],
        eval_raw: Callable[[str], tuple[Any, str]],
        jsonable: Callable[[Any], Any],
    ) -> None:
        self._call_raw = call_raw
        self._exec_raw = exec_raw
        self._eval_raw = eval_raw
        self._jsonable = jsonable

    def call_value(
        self,
        target: str,
        args: list[Any] | None = None,
        kwargs: dict[str, Any] | None = None,
    ) -> tuple[Any, str]:
        return self._call_raw(target, args or [], kwargs or {})

    def call_json(
        self,
        target: str,
        args: list[Any] | None = None,
        kwargs: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        result, stdout = self.call_value(target, args=args, kwargs=kwargs)
        return {
            "result": self._jsonable(result),
            "stdout": stdout,
        }

    def exec(self, code: str) -> str:
        return self._exec_raw(code)

    def eval(self, expression: str) -> tuple[Any, str]:
        return self._eval_raw(expression)

    def jsonable(self, value: Any) -> Any:
        return self._jsonable(value)


def _clamp(value: float, min_value: float, max_value: float) -> float:
    return max(min_value, min(max_value, value))


def _chunked(seq: Iterable[int], size: int) -> list[list[int]]:
    chunk: list[int] = []
    chunks: list[list[int]] = []
    for item in seq:
        chunk.append(item)
        if len(chunk) >= size:
            chunks.append(chunk)
            chunk = []
    if chunk:
        chunks.append(chunk)
    return chunks


def build_curated_specs(toolkit: CuratedToolkit) -> list[CuratedToolSpec]:
    specs: list[CuratedToolSpec] = []

    def add(spec: CuratedToolSpec) -> None:
        specs.append(spec)

    def ok_payload(**payload: Any) -> dict[str, Any]:
        payload["ok"] = True
        return payload

    def transport_play() -> dict[str, Any]:
        toolkit.call_value("transport.start")
        return ok_payload()

    add(
        CuratedToolSpec(
            name="fl_transport_play",
            doc="Start or pause playback (transport.start).",
            handler=transport_play,
        )
    )

    def transport_stop() -> dict[str, Any]:
        toolkit.call_value("transport.stop")
        return ok_payload()

    add(
        CuratedToolSpec(
            name="fl_transport_stop",
            doc="Stop playback (transport.stop).",
            handler=transport_stop,
        )
    )

    def transport_record_toggle() -> dict[str, Any]:
        toolkit.call_value("transport.record")
        return ok_payload()

    add(
        CuratedToolSpec(
            name="fl_transport_record_toggle",
            doc="Toggle recording (transport.record).",
            handler=transport_record_toggle,
        )
    )

    def transport_set_loop_mode(mode: str | int) -> dict[str, Any]:
        if isinstance(mode, str):
            mode_norm = mode.strip().lower()
            if mode_norm in {"song", "1", "true"}:
                desired = 1
            elif mode_norm in {"pattern", "0", "false"}:
                desired = 0
            else:
                raise ValueError("mode must be 'song' or 'pattern'.")
        else:
            desired = mode
        current, _ = toolkit.call_value("transport.getLoopMode")
        if current != desired:
            toolkit.call_value("transport.setLoopMode")
        return ok_payload()

    add(
        CuratedToolSpec(
            name="fl_transport_set_loop_mode",
            doc="Set loop mode to 'song' or 'pattern'.",
            handler=transport_set_loop_mode,
        )
    )

    def transport_set_song_pos(position: float | int, mode: int = -1) -> dict[str, Any]:
        toolkit.call_value("transport.setSongPos", kwargs={"position": position, "mode": mode})
        return ok_payload()

    add(
        CuratedToolSpec(
            name="fl_transport_set_song_pos",
            doc="Set song position (transport.setSongPos).",
            handler=transport_set_song_pos,
        )
    )

    def project_set_tempo(bpm: float) -> dict[str, Any]:
        code = (
            "import general, midi\n"
            f"general.processRECEvent(midi.REC_Tempo, int({bpm} * 1000), "
            "midi.REC_Control | midi.REC_UpdateControl)\n"
        )
        stdout = toolkit.exec(code)
        return ok_payload(stdout=stdout)

    add(
        CuratedToolSpec(
            name="fl_project_set_tempo",
            doc="Set project tempo using general.processRECEvent + midi.REC_Tempo.",
            handler=project_set_tempo,
        )
    )

    def session_summary() -> dict[str, Any]:
        result = {}
        result["fl_version"] = toolkit.call_value("ui.getVersion", args=[4])[0]
        result["api_version"] = toolkit.call_value("general.getVersion")[0]
        result["changed"] = toolkit.call_value("general.getChangedFlag")[0]
        result["channels"] = toolkit.call_value("channels.channelCount")[0]
        result["patterns"] = toolkit.call_value("patterns.patternCount")[0]
        result["current_pattern"] = toolkit.call_value("patterns.patternNumber")[0]
        result["playlist_tracks"] = toolkit.call_value("playlist.trackCount")[0]
        result["is_playing"] = toolkit.call_value("transport.isPlaying")[0]
        result["is_recording"] = toolkit.call_value("transport.isRecording")[0]
        result["loop_mode"] = toolkit.call_value("transport.getLoopMode")[0]
        result["song_pos"] = toolkit.call_value("transport.getSongPos")[0]
        return ok_payload(summary=toolkit.jsonable(result))

    add(
        CuratedToolSpec(
            name="fl_session_summary",
            doc="Return a summary of the current session state (version, counts, transport).",
            handler=session_summary,
        )
    )

    def channel_list(global_count: bool = False, use_global_index: bool = False) -> dict[str, Any]:
        count, _ = toolkit.call_value("channels.channelCount", kwargs={"globalCount": global_count})
        items: list[dict[str, Any]] = []
        for idx in range(count):
            name, _ = toolkit.call_value("channels.getChannelName", kwargs={"index": idx, "useGlobalIndex": use_global_index})
            color, _ = toolkit.call_value("channels.getChannelColor", kwargs={"index": idx, "useGlobalIndex": use_global_index})
            vol, _ = toolkit.call_value("channels.getChannelVolume", kwargs={"index": idx, "useGlobalIndex": use_global_index})
            pan, _ = toolkit.call_value("channels.getChannelPan", kwargs={"index": idx, "useGlobalIndex": use_global_index})
            fx, _ = toolkit.call_value("channels.getTargetFxTrack", kwargs={"index": idx, "useGlobalIndex": use_global_index})
            items.append(
                {
                    "index": idx,
                    "name": name,
                    "color": color,
                    "volume": vol,
                    "pan": pan,
                    "target_fx_track": fx,
                }
            )
        return ok_payload(channels=toolkit.jsonable(items))

    add(
        CuratedToolSpec(
            name="fl_channel_list",
            doc="List channel rack channels with basic properties.",
            handler=channel_list,
        )
    )

    def channel_set(
        index: int,
        name: str | None = None,
        color: int | None = None,
        volume: float | None = None,
        pan: float | None = None,
        pitch: float | None = None,
        target_fx_track: int | None = None,
        use_global_index: bool = False,
    ) -> dict[str, Any]:
        if name is not None:
            toolkit.call_value("channels.setChannelName", kwargs={"index": index, "name": name, "useGlobalIndex": use_global_index})
        if color is not None:
            toolkit.call_value("channels.setChannelColor", kwargs={"index": index, "color": color, "useGlobalIndex": use_global_index})
        if volume is not None:
            toolkit.call_value("channels.setChannelVolume", kwargs={"index": index, "volume": volume, "useGlobalIndex": use_global_index})
        if pan is not None:
            toolkit.call_value("channels.setChannelPan", kwargs={"index": index, "pan": pan, "useGlobalIndex": use_global_index})
        if pitch is not None:
            toolkit.call_value("channels.setChannelPitch", kwargs={"index": index, "pitch": pitch, "useGlobalIndex": use_global_index})
        if target_fx_track is not None:
            toolkit.call_value("channels.setTargetFxTrack", kwargs={"index": index, "track": target_fx_track, "useGlobalIndex": use_global_index})
        return ok_payload()

    add(
        CuratedToolSpec(
            name="fl_channel_set",
            doc="Set channel properties (name/color/volume/pan/pitch/target FX).",
            handler=channel_set,
        )
    )

    def channel_select(index: int, use_global_index: bool = False) -> dict[str, Any]:
        toolkit.call_value("channels.selectOneChannel", kwargs={"index": index, "useGlobalIndex": use_global_index})
        return ok_payload()

    add(
        CuratedToolSpec(
            name="fl_channel_select",
            doc="Select a single channel (channels.selectOneChannel).",
            handler=channel_select,
        )
    )

    def pattern_list(include_defaults: bool = False) -> dict[str, Any]:
        max_index, _ = toolkit.call_value("patterns.patternMax")
        items: list[dict[str, Any]] = []
        for idx in range(1, max_index + 1):
            if not include_defaults:
                is_default, _ = toolkit.call_value("patterns.isPatternDefault", kwargs={"index": idx})
                if is_default:
                    continue
            name, _ = toolkit.call_value("patterns.getPatternName", kwargs={"index": idx})
            color, _ = toolkit.call_value("patterns.getPatternColor", kwargs={"index": idx})
            length, _ = toolkit.call_value("patterns.getPatternLength", kwargs={"index": idx})
            items.append({"index": idx, "name": name, "color": color, "length": length})
        return ok_payload(patterns=toolkit.jsonable(items))

    add(
        CuratedToolSpec(
            name="fl_pattern_list",
            doc="List patterns (optionally including default/empty patterns).",
            handler=pattern_list,
        )
    )

    def pattern_select(index: int) -> dict[str, Any]:
        toolkit.call_value("patterns.jumpToPattern", kwargs={"index": index})
        return ok_payload()

    add(
        CuratedToolSpec(
            name="fl_pattern_select",
            doc="Select (and create if needed) a pattern by index.",
            handler=pattern_select,
        )
    )

    def pattern_rename(index: int, name: str) -> dict[str, Any]:
        toolkit.call_value("patterns.setPatternName", kwargs={"index": index, "name": name})
        return ok_payload()

    add(
        CuratedToolSpec(
            name="fl_pattern_rename",
            doc="Rename a pattern.",
            handler=pattern_rename,
        )
    )

    def sequencer_set_steps(
        channel_index: int,
        steps: list[int],
        value: bool = True,
        use_global_index: bool = False,
    ) -> dict[str, Any]:
        # Reduce round trips by chunking
        for chunk in _chunked(steps, 64):
            for step in chunk:
                toolkit.call_value(
                    "channels.setGridBit",
                    kwargs={
                        "index": channel_index,
                        "position": step,
                        "value": value,
                        "useGlobalIndex": use_global_index,
                    },
                )
        return ok_payload()

    add(
        CuratedToolSpec(
            name="fl_sequencer_set_steps",
            doc="Set step sequencer steps for a channel.",
            handler=sequencer_set_steps,
        )
    )

    def sequencer_clear_steps(
        channel_index: int,
        length: int = 16,
        use_global_index: bool = False,
    ) -> dict[str, Any]:
        for step in range(length):
            toolkit.call_value(
                "channels.setGridBit",
                kwargs={
                    "index": channel_index,
                    "position": step,
                    "value": False,
                    "useGlobalIndex": use_global_index,
                },
            )
        return ok_payload()

    add(
        CuratedToolSpec(
            name="fl_sequencer_clear_steps",
            doc="Clear step sequencer steps for a channel.",
            handler=sequencer_clear_steps,
        )
    )

    def mixer_list_tracks(max_tracks: int = 125) -> dict[str, Any]:
        items: list[dict[str, Any]] = []
        for idx in range(max_tracks):
            try:
                name, _ = toolkit.call_value("mixer.getTrackName", kwargs={"index": idx})
            except Exception:
                break
            vol, _ = toolkit.call_value("mixer.getTrackVolume", kwargs={"index": idx})
            pan, _ = toolkit.call_value("mixer.getTrackPan", kwargs={"index": idx})
            muted, _ = toolkit.call_value("mixer.isTrackMuted", kwargs={"index": idx})
            solo, _ = toolkit.call_value("mixer.isTrackSolo", kwargs={"index": idx})
            items.append({"index": idx, "name": name, "volume": vol, "pan": pan, "muted": muted, "solo": solo})
        return ok_payload(tracks=toolkit.jsonable(items))

    add(
        CuratedToolSpec(
            name="fl_mixer_list_tracks",
            doc="List mixer tracks with basic properties.",
            handler=mixer_list_tracks,
        )
    )

    def mixer_set_track(
        index: int,
        volume: float | None = None,
        pan: float | None = None,
        mute: bool | None = None,
        solo: bool | None = None,
        arm: bool | None = None,
    ) -> dict[str, Any]:
        if volume is not None:
            toolkit.call_value("mixer.setTrackVolume", kwargs={"index": index, "volume": volume})
        if pan is not None:
            toolkit.call_value("mixer.setTrackPan", kwargs={"index": index, "pan": pan})
        if mute is not None:
            toolkit.call_value("mixer.muteTrack", kwargs={"index": index, "value": 1 if mute else 0})
        if solo is not None:
            toolkit.call_value("mixer.soloTrack", kwargs={"index": index, "value": 1 if solo else 0})
        if arm is not None:
            toolkit.call_value("mixer.armTrack", kwargs={"index": index, "value": 1 if arm else 0})
        return ok_payload()

    add(
        CuratedToolSpec(
            name="fl_mixer_set_track",
            doc="Set mixer track properties (volume/pan/mute/solo/arm).",
            handler=mixer_set_track,
        )
    )

    def mixer_route(
        source_index: int,
        dest_index: int,
        enabled: bool = True,
        level: float | None = None,
        update_ui: bool = True,
    ) -> dict[str, Any]:
        toolkit.call_value(
            "mixer.setRouteTo",
            kwargs={
                "index": source_index,
                "destIndex": dest_index,
                "value": enabled,
                "updateUI": update_ui,
            },
        )
        if level is not None:
            toolkit.call_value(
                "mixer.setRouteToLevel",
                kwargs={
                    "index": source_index,
                    "destIndex": dest_index,
                    "level": level,
                },
            )
        if update_ui:
            toolkit.call_value("mixer.afterRoutingChanged")
        return ok_payload()

    add(
        CuratedToolSpec(
            name="fl_mixer_route",
            doc="Route a mixer track to another, optionally with send level.",
            handler=mixer_route,
        )
    )

    def plugin_list_params(
        index: int,
        slot_index: int = -1,
        limit: int = 64,
        use_global_index: bool = False,
    ) -> dict[str, Any]:
        count, _ = toolkit.call_value(
            "plugins.getParamCount",
            kwargs={"index": index, "slotIndex": slot_index, "useGlobalIndex": use_global_index},
        )
        count = min(count, limit)
        params: list[dict[str, Any]] = []
        for param in range(count):
            name, _ = toolkit.call_value(
                "plugins.getParamName",
                kwargs={
                    "paramIndex": param,
                    "index": index,
                    "slotIndex": slot_index,
                    "useGlobalIndex": use_global_index,
                },
            )
            value, _ = toolkit.call_value(
                "plugins.getParamValue",
                kwargs={
                    "paramIndex": param,
                    "index": index,
                    "slotIndex": slot_index,
                    "useGlobalIndex": use_global_index,
                },
            )
            params.append({"index": param, "name": name, "value": value})
        return ok_payload(params=toolkit.jsonable(params))

    add(
        CuratedToolSpec(
            name="fl_plugin_list_params",
            doc="List plugin parameters for a channel rack or mixer slot plugin.",
            handler=plugin_list_params,
        )
    )

    def plugin_set_param(
        index: int,
        param_index: int,
        value: float,
        slot_index: int = -1,
        use_global_index: bool = False,
    ) -> dict[str, Any]:
        toolkit.call_value(
            "plugins.setParamValue",
            kwargs={
                "paramIndex": param_index,
                "index": index,
                "slotIndex": slot_index,
                "value": value,
                "useGlobalIndex": use_global_index,
            },
        )
        return ok_payload()

    add(
        CuratedToolSpec(
            name="fl_plugin_set_param",
            doc="Set a plugin parameter value.",
            handler=plugin_set_param,
        )
    )

    def plugin_next_preset(
        index: int,
        slot_index: int = -1,
        use_global_index: bool = False,
    ) -> dict[str, Any]:
        toolkit.call_value(
            "plugins.nextPreset",
            kwargs={"index": index, "slotIndex": slot_index, "useGlobalIndex": use_global_index},
        )
        return ok_payload()

    add(
        CuratedToolSpec(
            name="fl_plugin_next_preset",
            doc="Advance to the next preset for a plugin.",
            handler=plugin_next_preset,
        )
    )

    def beat_make_hiphop(
        kick_channel: int,
        snare_channel: int,
        hat_channel: int,
        bars: int = 1,
        style: str = "boom_bap",
    ) -> dict[str, Any]:
        steps_per_bar = 16
        total_steps = steps_per_bar * bars
        kick_steps: list[int] = []
        snare_steps: list[int] = []
        hat_steps: list[int] = []
        for bar in range(bars):
            base = bar * steps_per_bar
            if style == "trap":
                kick_steps += [base + 0, base + 6, base + 10, base + 14]
                snare_steps += [base + 4, base + 12]
                hat_steps += [base + i for i in range(0, steps_per_bar, 1)]
            else:  # boom_bap
                kick_steps += [base + 0, base + 7, base + 10, base + 14]
                snare_steps += [base + 4, base + 12]
                hat_steps += [base + i for i in range(0, steps_per_bar, 2)]
        sequencer_clear_steps(kick_channel, total_steps)
        sequencer_clear_steps(snare_channel, total_steps)
        sequencer_clear_steps(hat_channel, total_steps)
        sequencer_set_steps(kick_channel, kick_steps)
        sequencer_set_steps(snare_channel, snare_steps)
        sequencer_set_steps(hat_channel, hat_steps)
        return ok_payload(
            steps={
                "kick": kick_steps,
                "snare": snare_steps,
                "hat": hat_steps,
            }
        )

    add(
        CuratedToolSpec(
            name="fl_beat_make_hiphop",
            doc="Generate a basic hip-hop drum pattern in the step sequencer.",
            handler=beat_make_hiphop,
        )
    )

    def mix_balance_peaks(
        track_indices: list[int],
        target_peak: float = 0.8,
        mode: int = 2,
        min_volume: float = 0.0,
        max_volume: float = 1.0,
        max_change: float | None = 0.2,
    ) -> dict[str, Any]:
        adjustments: list[dict[str, Any]] = []
        for idx in track_indices:
            peak, _ = toolkit.call_value("mixer.getTrackPeaks", kwargs={"index": idx, "mode": mode})
            if not peak or peak <= 0:
                continue
            current, _ = toolkit.call_value("mixer.getTrackVolume", kwargs={"index": idx})
            target = current * (target_peak / peak)
            if max_change is not None:
                target = _clamp(target, current - max_change, current + max_change)
            target = _clamp(target, min_volume, max_volume)
            toolkit.call_value("mixer.setTrackVolume", kwargs={"index": idx, "volume": target})
            adjustments.append({"index": idx, "peak": peak, "before": current, "after": target})
        return ok_payload(adjustments=toolkit.jsonable(adjustments))

    add(
        CuratedToolSpec(
            name="fl_mix_balance_peaks",
            doc="Auto-balance mixer track volumes based on current peak levels.",
            handler=mix_balance_peaks,
        )
    )

    return specs


def register_curated_tools(mcp: Any, toolkit: CuratedToolkit) -> dict[str, Any]:
    specs = build_curated_specs(toolkit)
    for spec in specs:
        handler = spec.handler
        handler.__name__ = spec.name
        handler.__doc__ = spec.doc
        mcp.tool()(handler)
    return {"ok": True, "tool_count": len(specs)}
