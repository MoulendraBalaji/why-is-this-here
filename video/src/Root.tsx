import React from "react";
import { Composition } from "remotion";
import { DemoVideo } from "./DemoVideo";

export const RemotionRoot: React.FC = () => {
  return (
    <Composition
      id="DemoVideo"
      component={DemoVideo}
      durationInFrames={2280}
      fps={30}
      width={1920}
      height={1080}
      defaultProps={{
        title: "Why Is This Here?",
        pitchLine: "It remembers why, and it notices when why has expired.",
        introFrames: 210,
        beat1aFrames: 120,
        beat1bFrames: 300,
        beat2Frames: 510,
        beat3aFrames: 650,
        beat3bFrames: 280,
        outroFrames: 210,
      }}
    />
  );
};
