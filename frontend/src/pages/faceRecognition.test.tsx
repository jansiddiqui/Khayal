import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as apiClient from "../api/client";
import type { FamilyMember, Patient, User } from "../api/client";
import { App } from "../App";
import { PrivacyPanel } from "../components/caregiver/PrivacyPanel";
import { copy } from "../copy";
import { t } from "../t";
import { renderWithProviders } from "../test/renderWithProviders";
import * as loader from "../vision/loader";
import { hintFor } from "./patient/FaceCamera";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return { ...actual, getMe: vi.fn(), getMyFaces: vi.fn(), listFamily: vi.fn(), setElderConsent: vi.fn(), listFaces: vi.fn(), getMoodToday: vi.fn(), fetchPhotoBlob: vi.fn() };
});
vi.mock("../vision/loader", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../vision/loader")>();
  return { ...actual, loadVision: vi.fn() };
});
const api = vi.mocked(apiClient);
const load = vi.mocked(loader.loadVision);
const c = copy.whoIsThis.camera;

const kamala: User = {
  id: 2, name: "Kamala", email: null, role: "patient", created_at: "", city: null, pinned_games: null,
  voice_task_enabled: false, voice_consent_at: null, face_enabled: true,
};
const rahul: FamilyMember = {
  id: 7, patient_id: 2, name: "Rahul", relation: "Grandson (son's son)", note: null,
  photos: [{ id: "p1", url: "/patients/2/family/7/photos/p1" }],
};
const elder: Patient = {
  id: 2, name: "Kamala Devi", city: null, pinned_games: null, voice_task_enabled: false, voice_consent_at: null,
  photos_enabled: true, has_photo: false, core_games: [], core_is_default: true, face_enabled: false,
};

beforeEach(() => {
  vi.resetAllMocks();
  localStorage.setItem("khayal.token", "t");
  api.getMe.mockResolvedValue(kamala);
  api.getMoodToday.mockResolvedValue({ asked: true, mood: null });
  api.listFamily.mockResolvedValue([rahul]);
  api.listFaces.mockResolvedValue([]);
  api.fetchPhotoBlob.mockResolvedValue(new Blob(["x"], { type: "image/jpeg" }));
});

describe("face recognition: what the elder hears (docs/vision/design.md section 4)", () => {
  it("guides one problem at a time, and only a good single face is matched", () => {
    expect(hintFor(0, [])).toBe(c.searching);
    expect(hintFor(2, [])).toBe(c.oneFace);
    expect(hintFor(1, ["small", "dark"])).toBe(c.closer);
    expect(hintFor(1, ["dark"])).toBe(c.moreLight);
    expect(hintFor(1, ["blurry"])).toBe(c.holdStill);
    expect(hintFor(1, ["turned"])).toBe(c.lookAtCamera);
    expect(hintFor(1, [])).toBeNull();
  });

  it("shows Use camera only when face recognition is on and someone has a usable face", async () => {
    api.getMyFaces.mockResolvedValue({ enabled: true, people: [{ member_id: 7, name: "Rahul", relation: "Grandson", faces: [{ model: loader.MODEL_TAG, vector: [1] }] }] });
    const first = renderWithProviders(<App />, { route: "/patient/who-is-this" });
    expect(await screen.findByRole("button", { name: c.use })).toBeInTheDocument();
    first.unmount();

    api.getMyFaces.mockResolvedValue({ enabled: true, people: [] });
    renderWithProviders(<App />, { route: "/patient/who-is-this" });
    expect(await screen.findByRole("button", { name: new RegExp(rahul.name) })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: c.use })).toBeNull();
  });

  it("does not offer the camera with face data from an older model (face-fp32), which is never compared", async () => {
    api.getMyFaces.mockResolvedValue({
      enabled: true,
      people: [{ member_id: 7, name: "Rahul", relation: "Grandson", faces: [{ model: "sface-int8-2021dec+yunet-2023mar", vector: [1] }] }],
    });
    renderWithProviders(<App />, { route: "/patient/who-is-this" });
    expect(await screen.findByRole("button", { name: new RegExp(rahul.name) })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: c.use })).toBeNull();
  });

  it("shows calm progress while the camera helper downloads, then asks to start the camera", async () => {
    api.getMyFaces.mockResolvedValue({ enabled: true, people: [] });
    let finish: (rt: loader.VisionRuntime) => void = () => undefined;
    load.mockImplementation((onProgress) => {
      onProgress?.(0.4);
      return new Promise((resolve) => (finish = resolve));
    });
    renderWithProviders(<App />, { route: "/patient/who-is-this/camera" });
    expect(await screen.findByText(c.getting(40))).toBeInTheDocument();
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "40");
    expect(screen.getByText(c.firstTime)).toBeInTheDocument();
    await act(async () => finish({} as loader.VisionRuntime));
    expect(await screen.findByRole("button", { name: c.start })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: c.back })).toBeInTheDocument();
  });

  it("explains kindly when the camera isn't allowed; the photos are one tap away", async () => {
    api.getMyFaces.mockResolvedValue({ enabled: true, people: [] });
    load.mockResolvedValue({} as loader.VisionRuntime);
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: { getUserMedia: vi.fn().mockRejectedValue(new DOMException("no", "NotAllowedError")) },
    });
    renderWithProviders(<App />, { route: "/patient/who-is-this/camera" });
    fireEvent.click(await screen.findByRole("button", { name: c.start }));
    expect(await screen.findByRole("alert")).toHaveTextContent(c.denied);
    fireEvent.click(screen.getByRole("button", { name: c.back }));
    expect(await screen.findByRole("heading", { name: copy.whoIsThis.title })).toBeInTheDocument();
  });

  it("a load failure offers Try again", async () => {
    api.getMyFaces.mockResolvedValue({ enabled: true, people: [] });
    load.mockRejectedValueOnce(new Error("offline")).mockResolvedValueOnce({} as loader.VisionRuntime);
    renderWithProviders(<App />, { route: "/patient/who-is-this/camera" });
    expect(await screen.findByRole("alert")).toHaveTextContent(c.loadFailed);
    fireEvent.click(screen.getByRole("button", { name: c.retry }));
    expect(await screen.findByRole("button", { name: c.start })).toBeInTheDocument();
  });
});

describe("face recognition opt-in (caregiver, DPDP Act 2023)", () => {
  const P = t.elderPanels.privacy;

  it("needs photos on, and both confirmations before it can be turned on", async () => {
    api.setElderConsent.mockResolvedValue({ patient: { ...elder, face_enabled: true }, deleted: 0 });
    renderWithProviders(<PrivacyPanel patient={elder} />);
    fireEvent.click(screen.getByRole("checkbox", { name: P.face }));
    const form = screen.getByRole("group", { name: P.faceConfirmTitle });
    const turnOn = within(form).getByRole("button", { name: P.faceTurnOn });
    expect(turnOn).toBeDisabled();
    fireEvent.click(within(form).getByLabelText(P.faceConfirmMembers));
    expect(turnOn).toBeDisabled();
    fireEvent.click(within(form).getByLabelText(P.faceConfirmMinors));
    fireEvent.click(turnOn);
    await waitFor(() =>
      expect(api.setElderConsent).toHaveBeenCalledWith(2, "face", true, { members_agreed: true, guardian_for_minors: true }),
    );
  });

  it("can't be turned on without family photos", () => {
    renderWithProviders(<PrivacyPanel patient={{ ...elder, photos_enabled: false }} />);
    expect(screen.getByRole("checkbox", { name: P.face })).toBeDisabled();
    expect(screen.getByText(P.faceNeedsPhotos)).toBeInTheDocument();
  });

  it("turning it off says how much face data goes, then deletes it", async () => {
    api.listFaces.mockResolvedValue([
      { member_id: 7, photo: "p1", model: loader.MODEL_TAG, quality: null, created_at: "" },
      { member_id: 7, photo: "p2", model: loader.MODEL_TAG, quality: null, created_at: "" },
    ]);
    api.setElderConsent.mockResolvedValue({ patient: { ...elder, face_enabled: false }, deleted: 2 });
    renderWithProviders(<PrivacyPanel patient={{ ...elder, face_enabled: true }} />);
    await waitFor(() => expect(api.listFaces).toHaveBeenCalled());
    fireEvent.click(screen.getByRole("checkbox", { name: P.face }));
    expect(await screen.findByText(P.faceOff(elder.name, 2))).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: P.turnOffDelete }));
    await waitFor(() => expect(api.setElderConsent).toHaveBeenCalledWith(2, "face", false, undefined));
  });
});
