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
  readonly clip1TrimBeforeFrames: number;
  readonly clip1DurationFrames: number;
  readonly clip2TrimBeforeFrames: number;
  readonly clip2DurationFrames: number;
  readonly clip3TrimBeforeFrames: number;
  readonly clip3DurationFrames: number;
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
      <div
        style={{
          display: "flex",
          alignItems: "center",
          gap: 36,
        }}
      >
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
        Powered by Hindsight Cloud · Band multi-agent room · Groq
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
        bottom: 36,
        backgroundColor: "rgba(23, 35, 31, 0.92)",
        color: "#F3F5F2",
        padding: "18px 28px",
        borderRadius: 8,
        borderLeft: `8px solid ${COLORS.tagYellow}`,
        display: "flex",
        alignItems: "center",
        gap: 20,
        fontFamily: "system-ui, -apple-system, sans-serif",
        opacity: interpolate(frame, [0, 0.4 * fps], [0, 1], {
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
          fontSize: 20,
          padding: "6px 14px",
          borderRadius: 4,
          whiteSpace: "nowrap",
        }}
      >
        {stepLabel}
      </span>
      <span style={{ fontSize: 26, fontWeight: 500 }}>{caption}</span>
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
          opacity: interpolate(frame, [0, 0.6 * fps], [0, 1], {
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
  clip1TrimBeforeFrames,
  clip1DurationFrames,
  clip2TrimBeforeFrames,
  clip2DurationFrames,
  clip3TrimBeforeFrames,
  clip3DurationFrames,
}) => {
  const { fps } = useVideoConfig();
  const introFrames = 7 * fps;
  const outroFrames = 6 * fps;

  const beat1Start = introFrames;
  const beat2Start = beat1Start + clip1DurationFrames;
  const beat3Start = beat2Start + clip2DurationFrames;
  const outroStart = beat3Start + clip3DurationFrames;

  return (
    <AbsoluteFill style={{ backgroundColor: COLORS.bg }}>
      <Sequence name="Title & Rule-Incident-Verdict" durationInFrames={introFrames}>
        <TitleAndRuleIncidentVerdict title={title} pitchLine={pitchLine} />
      </Sequence>

      <Sequence
        name="Beat 1: Memory OFF vs Memory ON Keep"
        from={beat1Start}
        durationInFrames={clip1DurationFrames}
      >
        <Video
          src={staticFile("clips/beat1_memory_off_keep.mp4")}
          trimBefore={clip1TrimBeforeFrames}
          objectFit="contain"
          style={{ width: "100%", height: "100%" }}
        />
        <CaptionBanner
          stepLabel="1-2 · MEMORY OFF vs ON"
          caption="Generic LLM advice vs. recalled INC-204 double-charge history -> Verdict: KEEP."
        />
      </Sequence>

      <Sequence
        name="Beat 2: Friday Rule Frays & Human Approves"
        from={beat2Start}
        durationInFrames={clip2DurationFrames}
      >
        <Video
          src={staticFile("clips/beat2_friday_fray_approve.mp4")}
          trimBefore={clip2TrimBeforeFrames}
          objectFit="contain"
          style={{ width: "100%", height: "100%" }}
        />
        <CaptionBanner
          stepLabel="3 · EXPIRY DETECTED"
          caption="Cord frays at DEC-112 (desk reopened Fridays) -> SAFE TO REMOVE -> Human approves."
        />
      </Sequence>

      <Sequence
        name="Beat 3: Ask Someone -> Teach Live -> Re-ask"
        from={beat3Start}
        durationInFrames={clip3DurationFrames}
      >
        <Video
          src={staticFile("clips/beat3_vendor_teach_rerun.mp4")}
          trimBefore={clip3TrimBeforeFrames}
          objectFit="contain"
          style={{ width: "100%", height: "100%" }}
        />
        <CaptionBanner
          stepLabel="4-5 · TEACHING LOOP"
          caption="No record -> ASK SOMEONE. Record the missing reason live -> Re-ask -> Informed KEEP."
        />
      </Sequence>

      <Sequence name="Closing Pitch Line" from={outroStart} durationInFrames={outroFrames}>
        <ClosingCard pitchLine={pitchLine} />
      </Sequence>
    </AbsoluteFill>
  );
};
