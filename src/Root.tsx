import React from "react";
import { Composition, Folder } from "remotion";
import { calculatePodcastShort, PodcastShort } from "./compositions/PodcastShort";
import { PODCAST_SHORTS } from "./compositions/PodcastShort/clips";

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Folder name="PodcastShorts">
        {PODCAST_SHORTS.map((id) => (
          <Composition
            key={id}
            id={id}
            component={PodcastShort}
            width={1080}
            height={1920}
            fps={30}
            durationInFrames={900}
            calculateMetadata={calculatePodcastShort}
            defaultProps={{ clipId: id, qa: false }}
          />
        ))}
      </Folder>
    </>
  );
};
