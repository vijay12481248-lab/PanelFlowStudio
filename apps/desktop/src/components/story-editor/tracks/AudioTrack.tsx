import React from "react";
import { Icons } from "@panelflow/ui";
import type { BgmTrack, SfxCue, StoryEditorState } from "@panelflow/shared-types";
import { AudioPeaks } from "./AudioPeaks";

export interface MusicTrackProps {
  bgmTracks: BgmTrack[];
  selectedObject: StoryEditorState["selected_object"];
  pxPerSec: number;
  isLocked: boolean;
  laneProps?: Record<string, any>;
  onSelectBgm: (id: string) => void;
  onOpenAudioLibrary?: (initialType?: "music" | "sfx") => void;
  onSetDraggingAudioClip: (drag: {
    type: "bgm";
    id: string;
    startMouseX: number;
    initialStartSec: number;
  } | null) => void;
  onSetTrimming: (trim: {
    type: "bgm";
    id: string;
    edge: "left" | "right";
    startMouseX: number;
    initialDuration: number;
    initialStartTimeSec?: number;
  } | null) => void;
  onDuplicateClip: (id: string) => void;
  onDeleteClip: (id: string) => void;
  onDropContract: (contract: any, dropSec: number) => void;
}

export const MusicTrack: React.FC<MusicTrackProps> = ({
  bgmTracks,
  selectedObject,
  pxPerSec,
  isLocked,
  laneProps,
  onSelectBgm,
  onOpenAudioLibrary,
  onSetDraggingAudioClip,
  onSetTrimming,
  onDuplicateClip,
  onDeleteClip,
  onDropContract,
}) => {
  return (
    <div
      data-timeline-lane="Music"
      {...laneProps}
      onDragOver={(e) => {
        e.preventDefault();
        e.dataTransfer.dropEffect = "copy";
      }}
      onDrop={(e) => {
        e.stopPropagation();
        e.preventDefault();
        const contractJson = e.dataTransfer.getData(
          "application/panelflow-audio-contract"
        );
        if (contractJson) {
          try {
            const contract = JSON.parse(contractJson);
            const rect = e.currentTarget.getBoundingClientRect();
            const dropSec = Math.max(0, (e.clientX - rect.left) / pxPerSec);
            onDropContract(contract, dropSec);
          } catch (err) {
            console.error("Drop error:", err);
          }
        }
      }}
      className="h-8 border-b border-edge/30 relative flex items-center bg-ink/40 group/track"
    >
      {bgmTracks.length === 0 && (
        <div
          onClick={() => onOpenAudioLibrary?.("music")}
          className="absolute inset-0 flex items-center justify-center text-[10px] text-warn/60 hover:text-warn hover:bg-warn/20 cursor-pointer border border-dashed border-warn/40 rounded transition-colors"
        >
          + Click to Add Background Music from Library
        </div>
      )}

      {bgmTracks.map((bgm) => {
        const clipLeft = bgm.start_time_sec * pxPerSec;
        const clipWidth = Math.max(80, bgm.duration_sec * pxPerSec);
        const isSelected =
          selectedObject?.type === "bgm" && selectedObject.id === bgm.id;

        return (
          <div
            key={bgm.id}
            onClick={(e) => {
              e.stopPropagation();
              onSelectBgm(bgm.id);
            }}
            onMouseDown={(e) => {
              if (isLocked) return;
              e.stopPropagation();
              onSetDraggingAudioClip({
                type: "bgm",
                id: bgm.id,
                startMouseX: e.clientX,
                initialStartSec: bgm.start_time_sec,
              });
            }}
            className={`absolute h-6 rounded-md px-1.5 flex items-center justify-between text-xs font-mono border transition-all cursor-move select-none ${
              isSelected
                ? "bg-warn/30 border-warn text-warn ring-1 ring-warn shadow-md"
                : "bg-warn/70 border-warn/40 text-warn hover:bg-warn/70 hover:border-warn"
            }`}
            style={{
              left: `${clipLeft}px`,
              width: `${clipWidth}px`,
            }}
            title={`BGM: ${bgm.title}\nStart: ${bgm.start_time_sec.toFixed(
              1
            )}s | Duration: ${bgm.duration_sec.toFixed(1)}s | Volume: ${Math.round(
              bgm.volume * 100
            )}%${bgm.loop ? " | Loop" : ""}`}
          >
            {/* Left Trim Handle */}
            {!isLocked && (
              <div
                onMouseDown={(e) => {
                  e.stopPropagation();
                  onSetTrimming({
                    type: "bgm",
                    id: bgm.id,
                    edge: "left",
                    startMouseX: e.clientX,
                    initialDuration: bgm.duration_sec,
                    initialStartTimeSec: bgm.start_time_sec,
                  });
                }}
                className="absolute left-0 top-0 bottom-0 w-2 cursor-ew-resize hover:bg-warn z-20"
                data-timeline-trim
                title="Drag to trim start"
              />
            )}

            {/* Clip Body: Title, Loop badge, Volume */}
            <div className="flex items-center gap-1.5 min-w-0 flex-1 overflow-hidden pointer-events-none">
              <span className="text-[10px] font-bold text-warn truncate">
                {bgm.title}
              </span>
              {bgm.loop && (
                <span
                  className="text-[8px] text-warn bg-warn/60 p-0.5 rounded shrink-0 flex items-center"
                  title="Looping"
                >
                  <Icons.Rotate className="w-2.5 h-2.5" />
                </span>
              )}
              <span className="text-[8px] text-warn/80 font-mono shrink-0">
                {Math.round(bgm.volume * 100)}%
              </span>
            </div>

            {/* Clip Right Controls: Waveform, Duplicate, Delete */}
            <div className="flex items-center gap-1 shrink-0 z-10">
              <AudioPeaks peaks={bgm.measured_peaks} />

              {/* Duplicate Button */}
              {!isLocked && (
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    onDuplicateClip(bgm.id);
                  }}
                  className="hover:text-white text-warn/80 p-0.5"
                  aria-label="Duplicate BGM Clip"
                  title="Duplicate BGM Clip"
                >
                  <Icons.Copy className="w-2.5 h-2.5" />
                </button>
              )}

              {/* Delete Button */}
              {!isLocked && (
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    onDeleteClip(bgm.id);
                  }}
                  className="hover:text-bad text-bad/80 p-0.5"
                  aria-label="Delete BGM Clip"
                  title="Delete BGM Clip"
                >
                  <Icons.Trash className="w-2.5 h-2.5" />
                </button>
              )}
            </div>

            {/* Right Trim Handle */}
            {!isLocked && (
              <div
                onMouseDown={(e) => {
                  e.stopPropagation();
                  onSetTrimming({
                    type: "bgm",
                    id: bgm.id,
                    edge: "right",
                    startMouseX: e.clientX,
                    initialDuration: bgm.duration_sec,
                  });
                }}
                className="absolute right-0 top-0 bottom-0 w-2 cursor-ew-resize hover:bg-warn z-20"
                data-timeline-trim
                title="Drag to trim duration"
              />
            )}
          </div>
        );
      })}
    </div>
  );
};

export interface SfxTrackProps {
  sfxCues: SfxCue[];
  selectedObject: StoryEditorState["selected_object"];
  pxPerSec: number;
  isLocked: boolean;
  laneProps?: Record<string, any>;
  onSelectSfx: (id: string) => void;
  onOpenAudioLibrary?: (initialType?: "music" | "sfx") => void;
  onSetDraggingAudioClip: (drag: {
    type: "sfx";
    id: string;
    startMouseX: number;
    initialStartSec: number;
  } | null) => void;
  onSetTrimming: (trim: {
    type: "sfx";
    id: string;
    edge: "left" | "right";
    startMouseX: number;
    initialDuration: number;
    initialStartTimeSec?: number;
  } | null) => void;
  onDuplicateClip: (id: string) => void;
  onDeleteClip: (id: string) => void;
  onDropContract: (contract: any, dropSec: number) => void;
}

export const SfxTrack: React.FC<SfxTrackProps> = ({
  sfxCues,
  selectedObject,
  pxPerSec,
  isLocked,
  laneProps,
  onSelectSfx,
  onOpenAudioLibrary,
  onSetDraggingAudioClip,
  onSetTrimming,
  onDuplicateClip,
  onDeleteClip,
  onDropContract,
}) => {
  return (
    <div
      data-timeline-lane="SFX"
      {...laneProps}
      onDragOver={(e) => {
        e.preventDefault();
        e.dataTransfer.dropEffect = "copy";
      }}
      onDrop={(e) => {
        e.stopPropagation();
        e.preventDefault();
        const contractJson = e.dataTransfer.getData(
          "application/panelflow-audio-contract"
        );
        if (contractJson) {
          try {
            const contract = JSON.parse(contractJson);
            const rect = e.currentTarget.getBoundingClientRect();
            const dropSec = Math.max(0, (e.clientX - rect.left) / pxPerSec);
            onDropContract(contract, dropSec);
          } catch (err) {
            console.error("Drop error:", err);
          }
        }
      }}
      className="h-8 border-b border-edge/30 relative flex items-center bg-ink/40 group/track"
    >
      {sfxCues.length === 0 && (
        <div
          onClick={() => onOpenAudioLibrary?.("sfx")}
          className="absolute inset-0 flex items-center justify-center text-[10px] text-info/60 hover:text-info hover:bg-info/20 cursor-pointer border border-dashed border-info/40 rounded transition-colors"
        >
          + Click to Add Sound Effects from Library
        </div>
      )}

      {sfxCues.map((sfx) => {
        const sLeft = sfx.start_time_sec * pxPerSec;
        const sWidth = Math.max(55, sfx.duration_sec * pxPerSec);
        const isSelected =
          selectedObject?.type === "sfx" && selectedObject.id === sfx.id;

        return (
          <div
            key={sfx.id}
            onClick={(e) => {
              e.stopPropagation();
              onSelectSfx(sfx.id);
            }}
            onMouseDown={(e) => {
              if (isLocked) return;
              e.stopPropagation();
              onSetDraggingAudioClip({
                type: "sfx",
                id: sfx.id,
                startMouseX: e.clientX,
                initialStartSec: sfx.start_time_sec,
              });
            }}
            className={`absolute h-6 rounded-md px-1.5 flex items-center justify-between text-xs font-mono border transition-all cursor-move select-none ${
              isSelected
                ? "bg-info/30 border-info text-info ring-1 ring-info shadow-md"
                : "bg-info/80 border-info/40 text-info hover:bg-info/80 hover:border-info"
            }`}
            style={{
              left: `${sLeft}px`,
              width: `${sWidth}px`,
            }}
            title={`SFX: ${sfx.name} (${sfx.category})\nStart: ${sfx.start_time_sec.toFixed(
              1
            )}s | Duration: ${sfx.duration_sec.toFixed(1)}s | Volume: ${Math.round(
              sfx.volume * 100
            )}%`}
          >
            {/* Left Trim Handle */}
            {!isLocked && (
              <div
                onMouseDown={(e) => {
                  e.stopPropagation();
                  onSetTrimming({
                    type: "sfx",
                    id: sfx.id,
                    edge: "left",
                    startMouseX: e.clientX,
                    initialDuration: sfx.duration_sec,
                    initialStartTimeSec: sfx.start_time_sec,
                  });
                }}
                className="absolute left-0 top-0 bottom-0 w-2 cursor-ew-resize hover:bg-info z-20"
                data-timeline-trim
                title="Drag to trim start"
              />
            )}

            <div className="flex items-center gap-1 overflow-hidden pointer-events-none">
              <Icons.Volume className="w-3 h-3 text-info shrink-0" />
              <span className="truncate text-[10px] font-bold text-info">
                {sfx.name}
              </span>
            </div>

            <div className="flex items-center gap-1 shrink-0 z-10">
              <span className="text-[8px] text-info/80 font-mono pointer-events-none">
                {Math.round(sfx.volume * 100)}%
              </span>

              {!isLocked && (
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    onDuplicateClip(sfx.id);
                  }}
                  className="hover:text-white text-info/80 p-0.5"
                  aria-label="Duplicate SFX Clip"
                  title="Duplicate SFX Clip"
                >
                  <Icons.Copy className="w-2.5 h-2.5" />
                </button>
              )}

              {!isLocked && (
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    onDeleteClip(sfx.id);
                  }}
                  className="hover:text-bad text-bad/80 p-0.5"
                  aria-label="Delete SFX Clip"
                  title="Delete SFX Clip"
                >
                  <Icons.Trash className="w-2.5 h-2.5" />
                </button>
              )}
            </div>

            {/* Right Trim Handle */}
            {!isLocked && (
              <div
                onMouseDown={(e) => {
                  e.stopPropagation();
                  onSetTrimming({
                    type: "sfx",
                    id: sfx.id,
                    edge: "right",
                    startMouseX: e.clientX,
                    initialDuration: sfx.duration_sec,
                  });
                }}
                className="absolute right-0 top-0 bottom-0 w-2 cursor-ew-resize hover:bg-info z-20"
                data-timeline-trim
                title="Drag to trim duration"
              />
            )}
          </div>
        );
      })}
    </div>
  );
};
