import React from "react";
import { Composition } from "remotion";
import { DemoVideo } from "./DemoVideo";

export const RemotionRoot: React.FC = () => {
  return (
    <Composition
      id="DemoVideo"
      component={DemoVideo}
      durationInFrames={2700}
      fps={30}
      width={1920}
      height={1080}
      defaultProps={{
        title: "Why Is This Here?",
        pitchLine: "It remembers why, and it notices when why has expired.",
        clip1TrimBeforeFrames: 0,
        clip1DurationFrames: 780,
        clip2TrimBeforeFrames: 0,
        clip2DurationFrames: 750,
        clip3TrimBeforeFrames: 0,
        clip3DurationFrames: 780,
      }}
    />
  );
};
