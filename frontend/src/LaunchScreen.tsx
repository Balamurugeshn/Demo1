import { useEffect } from "react";
import "./LaunchScreen.css";

function Traveller({ variant }: { variant: "one" | "two" }) {
  return <div className={`launch-traveller ${variant}`}>
    <div className="launch-backpack" />
    <div className="launch-head"><i className="launch-hair" /><i className="launch-eye left" /><i className="launch-eye right" /><i className="launch-smile" /></div>
    <div className="launch-body"><i /></div>
    <div className="launch-arm left" /><div className="launch-arm right" />
    <div className="launch-leg left" /><div className="launch-leg right" />
  </div>;
}

export default function LaunchScreen({ onDone }: { onDone: () => void }) {
  useEffect(() => {
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const timeout = window.setTimeout(onDone, reduced ? 250 : 4600);
    return () => window.clearTimeout(timeout);
  }, [onDone]);

  return <div className="eden-launch" role="region" aria-label="Opening Eden travel assistant">
    <div className="launch-scene" aria-hidden="true">
      <div className="launch-sun" /><div className="launch-hill hill-far" /><div className="launch-hill hill-mid" /><div className="launch-hill hill-near" />
      <div className="launch-tree tree-left" /><div className="launch-tree tree-right" />
      <div className="launch-road"><div className="launch-road-markings" /></div>
      <div className="launch-car"><div className="launch-car-roof"><i /><i /></div><div className="launch-car-body"><i className="launch-car-light" /></div><i className="launch-wheel front" /><i className="launch-wheel rear" /></div>
      <div className="launch-friends"><Traveller variant="one" /><Traveller variant="two" /><div className="launch-question">Where to next?</div></div>
      <div className="launch-eden"><div className="launch-eden-face"><i /><i /><b /></div><div className="launch-eden-body"><span>e</span></div><div className="launch-eden-shadow" /><div className="launch-answer">Let's find your next adventure!</div></div>
    </div>
    <div className="launch-brand" aria-hidden="true"><div className="launch-mark"><span>e</span><i /></div><div className="launch-wordmark">eden<span>.</span></div><p>Your travel companion</p><div className="launch-progress"><i /></div></div>
    <button type="button" className="launch-skip" onClick={onDone}>Skip intro <span aria-hidden="true">↗</span></button>
  </div>;
}
