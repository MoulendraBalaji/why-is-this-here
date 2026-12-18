import React from "react";
import { Video } from "@remotion/media";
import {
  AbsoluteFill,
  Easing,
  Sequence,
  interpolate,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";

const COLORS = {
  bg: "#E7EAE6",
  ink: "#17231F",
  muted: "#4A5A54",
  tagYellow: "#F2C230",
  keep: "#1F4E8C",
  remove: "#2E6B4F",
  ask: "#5B4A8A",
  surface: "#F3F5F2",
};

type DemoProps = {
  readonly title: string;
  readonly pitchLine: string;
  readonly introFrames: number;
  readonly beat1aFrames: number;
  readonly beat1bFrames: number;
  readonly beat2Frames: number;
  readonly beat3aFrames: number;
  readonly beat3bFrames: number;
  readonly outroFrames: number;
};

const TitleAndRuleIncidentVerdict: React.FC<{
  readonly title: string;
  readonly pitchLine: string;
}> = ({ title, pitchLine }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  return (
    <AbsoluteFill
      style={{
        backgroundColor: COLORS.bg,
        color: COLORS.ink,
        padding: 96,
        justifyContent: "space-between",
        fontFamily: "system-ui, -apple-system, sans-serif",
      }}
    >
      <div>
        <div
          style={{
            fontSize: 24,
            fontWeight: 700,
            letterSpacing: "0.08em",
            textTransform: "uppercase",
            color: COLORS.muted,
            opacity: interpolate(frame, [0, 0.5 * fps], [0, 1], {
              extrapolateLeft: "clamp",
              extrapolateRight: "clamp",
            }),
          }}
        >
          HackwithHyderabad 4.0 · Tiffinly Rule Memory
        </div>
        <h1
          style={{
            fontSize: 88,
            fontWeight: 700,
            margin: "18px 0 14px",
            letterSpacing: "-0.03em",
            lineHeight: 1.05,
            opacity: interpolate(frame, [0.1 * fps, 0.7 * fps], [0, 1], {
              extrapolateLeft: "clamp",
              extrapolateRight: "clamp",
              easing: Easing.bezier(0.16, 1, 0.3, 1),
            }),
            translate: interpolate(
              frame,
              [0.1 * fps, 0.7 * fps],
              ["0px 24px", "0px 0px"],
              {
                extrapolateLeft: "clamp",
                extrapolateRight: "clamp",
                easing: Easing.bezier(0.16, 1, 0.3, 1),
              }
            ),
          }}
        >
          {title}
        </h1>
        <p
          style={{
            fontSize: 34,
            color: COLORS.muted,
            margin: 0,
            opacity: interpolate(frame, [0.4 * fps, 1.0 * fps], [0, 1], {
              extrapolateLeft: "clamp",
              extrapolateRight: "clamp",
            }),
          }}
        >
          {pitchLine}
        </p>
      </div>

      {/* Short "rule -> incident -> verdict" animation */}
      <div style={{ display: "flex", alignItems: "center", gap: 36 }}>
        <div
          style={{
            flex: 1,
            backgroundColor: COLORS.surface,
            border: `3px solid ${COLORS.ink}`,
            borderRadius: 10,
            padding: "28px 32px",
            opacity: interpolate(frame, [1.2 * fps, 1.8 * fps], [0, 1], {
              extrapolateLeft: "clamp",
              extrapolateRight: "clamp",
            }),
            translate: interpolate(
              frame,
              [1.2 * fps, 1.8 * fps],
              ["0px 20px", "0px 0px"],
              { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
            ),
          }}
        >
          <div style={{ fontSize: 18, fontWeight: 700, color: COLORS.muted }}>
            01 · RULE
          </div>
          <div style={{ fontSize: 30, fontWeight: 700, marginTop: 8 }}>
            30s payment retry delay
          </div>
        </div>

        <div
          style={{
            fontSize: 44,
            fontWeight: 700,
            opacity: interpolate(frame, [2.1 * fps, 2.5 * fps], [0, 1], {
              extrapolateLeft: "clamp",
              extrapolateRight: "clamp",
            }),
          }}
        >
          →
        </div>

        <div
          style={{
            flex: 1,
            backgroundColor: COLORS.surface,
            border: `3px solid ${COLORS.ink}`,
            borderRadius: 10,
            padding: "28px 32px",
            opacity: interpolate(frame, [2.3 * fps, 2.9 * fps], [0, 1], {
              extrapolateLeft: "clamp",
              extrapolateRight: "clamp",
            }),
            translate: interpolate(
              frame,
              [2.3 * fps, 2.9 * fps],
              ["0px 20px", "0px 0px"],
              { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
            ),
          }}
        >
          <div style={{ fontSize: 18, fontWeight: 700, color: COLORS.muted }}>
            02 · INCIDENT
          </div>
          <div style={{ fontSize: 30, fontWeight: 700, marginTop: 8 }}>
            INC-204 · 147 double charges
          </div>
        </div>

        <div
          style={{
            fontSize: 44,
            fontWeight: 700,
            opacity: interpolate(frame, [3.2 * fps, 3.6 * fps], [0, 1], {
              extrapolateLeft: "clamp",
              extrapolateRight: "clamp",
            }),
          }}
        >
          →
        </div>

        <div
          style={{
            flex: 1,
            backgroundColor: COLORS.tagYellow,
            border: `4px solid ${COLORS.ink}`,
            borderRadius: 10,
            padding: "28px 32px",
            opacity: interpolate(frame, [3.4 * fps, 4.0 * fps], [0, 1], {
              extrapolateLeft: "clamp",
              extrapolateRight: "clamp",
            }),
            scale: interpolate(frame, [3.4 * fps, 4.0 * fps], [0.92, 1], {
              extrapolateLeft: "clamp",
              extrapolateRight: "clamp",
              output: "perceptual-scale",
            }),
          }}
        >
          <div style={{ fontSize: 18, fontWeight: 700, color: COLORS.keep }}>
            03 · VERDICT TAG
          </div>
          <div
            style={{
              fontSize: 34,
              fontWeight: 800,
              marginTop: 8,
              color: COLORS.keep,
            }}
          >
            ■ KEEP (with proof)
          </div>
        </div>
      </div>

      <div style={{ fontSize: 24, color: COLORS.muted }}>
        Hindsight Cloud memory · Band multi-agent room (Intake → Historian → Challenger) · Groq
      </div>
    </AbsoluteFill>
  );
};

const CaptionBanner: React.FC<{
  readonly stepLabel: string;
  readonly caption: string;
}> = ({ stepLabel, caption }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  return (
    <div
      style={{
        position: "absolute",
        left: 64,
        right: 64,
        bottom: 32,
        backgroundColor: "rgba(23, 35, 31, 0.92)",
        color: "#F3F5F2",
        padding: "16px 26px",
        borderRadius: 8,
        borderLeft: `8px solid ${COLORS.tagYellow}`,
        display: "flex",
        alignItems: "center",
        gap: 18,
        fontFamily: "system-ui, -apple-system, sans-serif",
        opacity: interpolate(frame, [0, 0.35 * fps], [0, 1], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
        }),
      }}
    >
      <span
        style={{
          backgroundColor: COLORS.tagYellow,
          color: COLORS.ink,
          fontWeight: 800,
          fontSize: 19,
          padding: "6px 14px",
          borderRadius: 4,
          whiteSpace: "nowrap",
        }}
      >
        {stepLabel}
      </span>
      <span style={{ fontSize: 24, fontWeight: 500 }}>{caption}</span>
    </div>
  );
};

const ClosingCard: React.FC<{ readonly pitchLine: string }> = ({ pitchLine }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  return (
    <AbsoluteFill
      style={{
        backgroundColor: COLORS.ink,
        color: COLORS.bg,
        justifyContent: "center",
        alignItems: "center",
        padding: 120,
        textAlign: "center",
        fontFamily: "system-ui, -apple-system, sans-serif",
      }}
    >
      <div
        style={{
          backgroundColor: COLORS.tagYellow,
          color: COLORS.ink,
          fontSize: 22,
          fontWeight: 800,
          padding: "10px 22px",
          borderRadius: 6,
          marginBottom: 32,
          opacity: interpolate(frame, [0, 0.5 * fps], [0, 1], {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
          }),
        }}
      >
        WHY IS THIS HERE?
      </div>
      <h2
        style={{
          fontSize: 64,
          fontWeight: 700,
          lineHeight: 1.15,
          margin: 0,
          maxWidth: 1300,
          opacity: interpolate(frame, [0.3 * fps, 1.0 * fps], [0, 1], {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
          }),
        }}
      >
        “{pitchLine}”
      </h2>
    </AbsoluteFill>
  );
};

export const DemoVideo: React.FC<DemoProps> = ({
  title,
  pitchLine,
  introFrames,
  beat1aFrames,
  beat1bFrames,
  beat2Frames,
  beat3aFrames,
  beat3bFrames,
  outroFrames,
}) => {
  const { fps } = useVideoConfig();

  const b1aStart = introFrames;
  const b1bStart = b1aStart + beat1aFrames;
  const b2Start = b1bStart + beat1bFrames;
  const b3aStart = b2Start + beat2Frames;
  const b3bStart = b3aStart + beat3aFrames;
  const outroStart = b3bStart + beat3bFrames;

  return (
    <AbsoluteFill style={{ backgroundColor: COLORS.bg }}>
      <Sequence name="Intro: Title & Rule-Incident-Verdict" durationInFrames={introFrames}>
        <TitleAndRuleIncidentVerdict title={title} pitchLine={pitchLine} />
      </Sequence>

      <Sequence
        name="Beat 1A: Ask Payment Retry Rule"
        from={b1aStart}
        durationInFrames={beat1aFrames}
      >
        <Video
          src={staticFile("clips/beat1_memory_off_keep.mp4")}
          trimBefore={0}
          objectFit="contain"
          style={{ width: "100%", height: "100%" }}
        />
        <CaptionBanner
          stepLabel="1 · MEMORY OFF vs ON"
          caption="Toggle side-by-side memory comparison and inspect the 30s payment retry delay."
        />
      </Sequence>

      <Sequence
        name="Beat 1B: Generic Answer vs Keep With INC-204"
        from={b1bStart}
        durationInFrames={beat1bFrames}
      >
        <Video
          src={staticFile("clips/beat1_memory_off_keep.mp4")}
          trimBefore={25 * fps}
          playbackRate={0.6}
          objectFit="contain"
          style={{ width: "100%", height: "100%" }}
        />
        <CaptionBanner
          stepLabel="2 · MEMORY ON -> KEEP"
          caption="Left: generic LLM guesswork. Right: recalled INC-204 double-charge trace + DEC-019 -> KEEP."
        />
      </Sequence>

      <Sequence
        name="Beat 2: Friday Rule Frays & Human Approves"
        from={b2Start}
        durationInFrames={beat2Frames}
      >
        <Video
          src={staticFile("clips/beat2_friday_fray_approve.mp4")}
          trimBefore={22 * fps}
          playbackRate={0.98}
          objectFit="contain"
          style={{ width: "100%", height: "100%" }}
        />
        <CaptionBanner
          stepLabel="3 · CORD FRAYS -> SAFE TO REMOVE"
          caption="Cord frays at DEC-112 (desk reopened Fridays). Meera Krishnan approves & retains decision."
        />
      </Sequence>

      <Sequence
        name="Beat 3A: Vendor Approval Ask Someone & Live Teaching"
        from={b3aStart}
        durationInFrames={beat3aFrames}
      >
        <Video
          src={staticFile("clips/beat3_vendor_teach_rerun.mp4")}
          trimBefore={19 * fps}
          playbackRate={1.25}
          objectFit="contain"
          style={{ width: "100%", height: "100%" }}
        />
        <CaptionBanner
          stepLabel="4 · ASK SOMEONE -> TEACH LIVE"
          caption="Nothing recorded for Annapurna Dairy -> Ask someone. Record DEC-201 live into Hindsight."
        />
      </Sequence>

      <Sequence
        name="Beat 3B: Re-ask Now Returns Informed Keep"
        from={b3bStart}
        durationInFrames={beat3bFrames}
      >
        <Video
          src={staticFile("clips/beat3_vendor_teach_rerun.mp4")}
          trimBefore={46 * fps}
          playbackRate={0.55}
          objectFit="contain"
          style={{ width: "100%", height: "100%" }}
        />
        <CaptionBanner
          stepLabel="5 · ASK AGAIN -> IT KNOWS"
          caption="Re-asking the exact same question now recalls DEC-201 and returns KEEP."
        />
      </Sequence>

      <Sequence name="Closing Pitch Line" from={outroStart} durationInFrames={outroFrames}>
        <ClosingCard pitchLine={pitchLine} />
      </Sequence>
    </AbsoluteFill>
  );
};
