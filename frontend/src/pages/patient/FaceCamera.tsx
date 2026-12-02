import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Camera, RefreshCw, RotateCcw, SwitchCamera } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router";
import { getMyFaces } from "../../api/client";
import { BigButton } from "../../components/BigButton";
import { Layout } from "../../components/Layout";
import { copy } from "../../copy";
import { useReadAloud } from "../../readAloud/ReadAloudContext";
import { loadVision, MODEL_TAG, type VisionRuntime } from "../../vision/loader";
import { Agreement, scorePeople, voteFrame, type EnrolledPerson } from "../../vision/match";
import { detectFaces, embedFace } from "../../vision/pipeline";
import type { QualityProblem } from "../../vision/quality";
import { FRAME_INTERVAL_MS, FRAMES_BEFORE_UNSURE, MATCH_RULE, QUALITY_LIMITS } from "../../vision/settings";

type Phase =
  | { kind: "loading"; fraction: number }
  | { kind: "loadFailed" }
  | { kind: "ready" }
  | { kind: "live"; hint: string }
  | { kind: "named"; person: EnrolledPerson }
  | { kind: "unsure" }
  | { kind: "noCamera" | "denied" };

const c = copy.whoIsThis.camera;

/** What to say for a frame that can't be matched yet (docs/vision/design.md section 4). */
export function hintFor(faces: number, problems: readonly QualityProblem[]): string | null {
  if (faces === 0) return c.searching;
  if (faces > 1) return c.oneFace;
  const first = problems[0];
  if (first === "small") return c.closer;
  if (first === "dark") return c.moreLight;
  if (first === "bright") return c.lessLight;
  if (first === "blurry") return c.holdStill;
  if (first === "turned") return c.lookAtCamera;
  return null;
}

/**
 * "Use camera" on "Who is this?" (face-recognition): the elder points the phone at a family
 * member and hears who it is, or "I'm not sure". Everything runs on this phone; camera pictures
 * are never stored or sent. Nothing ends by itself, and Back always returns to the photos.
 */
export function FaceCamera() {
  const navigate = useNavigate();
  const { speak } = useReadAloud();
  const faces = useQuery({ queryKey: ["myFaces"], queryFn: getMyFaces });
  const people: EnrolledPerson[] = useMemo(
    () =>
      (faces.data?.people ?? [])
        .map((p) => ({
          memberId: p.member_id,
          name: p.name,
          relation: p.relation,
          vectors: p.faces.filter((f) => f.model === MODEL_TAG).map((f) => Float32Array.from(f.vector)),
        }))
        .filter((p) => p.vectors.length > 0),
    [faces.data],
  );
  const [phase, setPhase] = useState<Phase>({ kind: "loading", fraction: 0 });
  const [facing, setFacing] = useState<"environment" | "user">("environment");
  const [unsureTimes, setUnsureTimes] = useState(0);
  const runtime = useRef<VisionRuntime | null>(null);
  const video = useRef<HTMLVideoElement>(null);
  const stream = useRef<MediaStream | null>(null);
  const timer = useRef<number | null>(null);

  const load = useCallback(() => {
    setPhase({ kind: "loading", fraction: 0 });
    loadVision((fraction) => setPhase((p) => (p.kind === "loading" ? { kind: "loading", fraction } : p)))
      .then((rt) => {
        runtime.current = rt;
        setPhase({ kind: "ready" });
      })
      .catch(() => setPhase({ kind: "loadFailed" }));
  }, []);
  useEffect(load, [load]);

  const stopLoop = () => {
    if (timer.current !== null) window.clearTimeout(timer.current);
    timer.current = null;
  };
  const stopCamera = useCallback(() => {
    stopLoop();
    stream.current?.getTracks().forEach((t) => t.stop());
    stream.current = null;
  }, []);
  useEffect(() => stopCamera, [stopCamera]);
  // The camera stops when the app goes to the background.
  useEffect(() => {
    const onHide = () => {
      if (document.visibilityState === "hidden") {
        stopCamera();
        setPhase((p) => (p.kind === "live" ? { kind: "ready" } : p));
      }
    };
    document.addEventListener("visibilitychange", onHide);
    return () => document.removeEventListener("visibilitychange", onHide);
  }, [stopCamera]);

  const analyse = useCallback(() => {
    const rt = runtime.current;
    const v = video.current;
    if (!rt || !v) return;
    const agreement = new Agreement(MATCH_RULE);
    let goodFrames = 0;
    const tick = async () => {
      if (v.readyState >= 2 && v.videoWidth > 0) {
        const found = await detectFaces(rt, v);
        let hint = hintFor(found.length, []);
        if (found.length === 1) {
          const sample = await embedFace(rt, v, found[0]!, QUALITY_LIMITS);
          hint = hintFor(1, sample.quality.problems);
          if (hint === null) {
            goodFrames++;
            const winner = agreement.push(voteFrame(scorePeople(sample.vector, people), MATCH_RULE));
            const person = people.find((p) => p.memberId === winner);
            if (person) {
              stopLoop();
              setPhase({ kind: "named", person });
              speak(copy.whoIsThis.thisIs(person.name, person.relation), { force: true });
              return;
            }
            if (goodFrames >= FRAMES_BEFORE_UNSURE) {
              stopLoop();
              setUnsureTimes((n) => n + 1);
              setPhase({ kind: "unsure" });
              speak(c.notSure, { force: true });
              return;
            }
            hint = c.looking;
          }
        }
        setPhase({ kind: "live", hint: hint ?? c.looking });
      }
      timer.current = window.setTimeout(() => void tick(), FRAME_INTERVAL_MS);
    };
    stopLoop();
    setPhase({ kind: "live", hint: c.searching });
    void tick();
  }, [people, speak]);

  const startCamera = useCallback(
    async (mode: "environment" | "user") => {
      stopCamera();
      if (!navigator.mediaDevices?.getUserMedia) {
        setPhase({ kind: "noCamera" });
        return;
      }
      try {
        const s = await navigator.mediaDevices.getUserMedia({ video: { facingMode: mode, width: { ideal: 640 } }, audio: false });
        stream.current = s;
        if (video.current) {
          video.current.srcObject = s;
          await video.current.play().catch(() => undefined);
        }
        analyse();
      } catch (error) {
        const name = error instanceof DOMException ? error.name : "";
        setPhase({ kind: name === "NotAllowedError" || name === "SecurityError" ? "denied" : "noCamera" });
      }
    },
    [analyse, stopCamera],
  );

  const back = () => {
    stopCamera();
    navigate("/patient/who-is-this");
  };
  const showVideo = phase.kind === "live" || phase.kind === "named" || phase.kind === "unsure";
  const percent = phase.kind === "loading" ? Math.round(phase.fraction * 100) : 100;

  return (
    <Layout title={c.title} spokenIntro={c.intro} compact>
      {/* The camera picture, with an oval to put the face in. Never stored or sent. */}
      <div className={`relative min-h-0 flex-1 overflow-hidden rounded-2xl bg-ink ${showVideo ? "" : "hidden"}`}>
        <video
          ref={video}
          muted
          playsInline
          aria-label={c.cameraView}
          className={`size-full object-cover ${facing === "user" ? "-scale-x-100" : ""}`}
        />
        <svg aria-hidden="true" className="pointer-events-none absolute inset-0 size-full" viewBox="0 0 100 100" preserveAspectRatio="none">
          <ellipse cx="50" cy="46" rx="27" ry="34" fill="none" stroke="white" strokeWidth="1.2" strokeDasharray="3 2" vectorEffect="non-scaling-stroke" />
        </svg>
      </div>

      {phase.kind === "loading" && (
        <div className="flex flex-1 flex-col justify-center gap-4" role="status" aria-live="polite">
          <p className="text-2xl">{c.intro}</p>
          <p className="text-2xl font-semibold">{c.getting(percent)}</p>
          <div className="h-4 overflow-hidden rounded-full bg-sunken" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent} aria-label={c.getting(percent)}>
            <div className="h-full rounded-full bg-brand transition-[width] duration-300 ease-calm" style={{ width: `${percent}%` }} />
          </div>
          <p className="text-xl text-ink-soft">{c.firstTime}</p>
        </div>
      )}

      {phase.kind === "ready" && (
        <div className="flex flex-1 flex-col justify-center gap-6">
          <p className="text-2xl">{c.intro}</p>
          <BigButton label={c.start} icon={<Camera />} onClick={() => void startCamera(facing)} />
        </div>
      )}

      {(phase.kind === "loadFailed" || phase.kind === "noCamera" || phase.kind === "denied") && (
        <div className="flex flex-1 flex-col justify-center gap-6" role="alert">
          <p className="text-2xl">{phase.kind === "loadFailed" ? c.loadFailed : phase.kind === "denied" ? c.denied : c.noCamera}</p>
          {phase.kind === "loadFailed" && <BigButton label={c.retry} icon={<RotateCcw />} onClick={load} />}
        </div>
      )}

      {phase.kind === "live" && (
        <p className="text-2xl font-semibold" role="status" aria-live="polite">
          {phase.hint}
        </p>
      )}
      {phase.kind === "named" && (
        <p className="rounded-2xl border-4 border-calm bg-calm-soft p-4 text-3xl font-semibold" role="status">
          {copy.whoIsThis.thisIs(phase.person.name, phase.person.relation)}
        </p>
      )}
      {phase.kind === "unsure" && (
        <div className="flex flex-col gap-1 rounded-2xl border-4 border-line-strong bg-surface p-4" role="status">
          <p className="text-2xl font-semibold">{c.notSure}</p>
          {unsureTimes >= 3 && <p className="text-xl">{c.lookAtPhotos}</p>}
        </div>
      )}

      <div className="flex shrink-0 flex-col gap-3">
        {(phase.kind === "named" || phase.kind === "unsure") && <BigButton label={c.again} icon={<RefreshCw />} onClick={analyse} />}
        {phase.kind === "live" && (
          <BigButton
            label={c.turn}
            icon={<SwitchCamera />}
            variant="secondary"
            onClick={() => {
              const next = facing === "environment" ? "user" : "environment";
              setFacing(next);
              void startCamera(next);
            }}
          />
        )}
        <BigButton label={c.back} icon={<ArrowLeft className="flip-rtl" />} variant="secondary" onClick={back} />
      </div>
    </Layout>
  );
}
