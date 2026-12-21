import { Cpu, FolderOpen, Mic, Settings } from "lucide-react";
import type { Project, SettingsResponse } from "../types/project";

export type WizardStep = 1 | 2 | 3 | 4;

interface WizardHeaderProps {
  currentStep: WizardStep;
  project: Project | null;
  settings: SettingsResponse | null;
  onSelectStep: (step: WizardStep) => void;
  onOpenProjects: () => void;
  onOpenSettings: () => void;
}

const STEPS: { id: WizardStep; label: string }[] = [
  { id: 1, label: "Source & Trim" },
  { id: 2, label: "AI Processing" },
  { id: 3, label: "Clip Editor" },
  { id: 4, label: "Preview & Export" },
];

export function WizardHeader({
  currentStep,
  project,
  settings,
  onSelectStep,
  onOpenProjects,
  onOpenSettings,
}: WizardHeaderProps) {
  const hasSource = Boolean(
    project &&
      (project.status !== "draft" || project.has_trimmed_video || project.source.media_info)
  );
  const isReady = Boolean(project && project.has_trimmed_video && project.has_original_audio);

  const canVisitStep = (step: WizardStep): boolean => {
    if (step === 1) return true;
    if (step === 2) return hasSource && project?.source.kind !== "imported_pack";
    if (step === 3) return isReady;
    if (step === 4) return isReady;
    return false;
  };

  return (
    <header className="studio-header">
      <div className="brand-group">
        <div className="brand-mark" aria-hidden="true">
          <Mic size={18} strokeWidth={2.4} />
        </div>
        <div>
          <h1 className="brand-title">Choicer Voicer Dub-Pack Studio</h1>
          <div className="brand-sub">
            {project ? project.pack_info.name : "v0.5+ Dub Mode Generator"}
          </div>
        </div>
      </div>

      <nav className="wizard-steps" aria-label="Dub pack workflow steps">
        {STEPS.map((step) => {
          const enabled = canVisitStep(step.id);
          const isActive = currentStep === step.id;
          const isDone =
            (step.id === 1 && hasSource && currentStep > 1) ||
            (step.id === 2 && isReady && currentStep > 2) ||
            (step.id === 3 && Boolean(project?.clips.length) && currentStep > 3);

          return (
            <button
              key={step.id}
              id={`wizard-step-${step.id}`}
              type="button"
              className={`step-btn ${isActive ? "active" : ""} ${isDone ? "done" : ""}`}
              disabled={!enabled}
              onClick={() => onSelectStep(step.id)}
            >
              <span className="step-index">{step.id}</span>
              <span>{step.label}</span>
            </button>
          );
        })}
      </nav>

      <div className="header-actions">
        {settings && (
          <span
            className={`badge ${settings.hardware.resolved_device === "cuda" ? "badge-teal" : ""}`}
            title={
              settings.hardware.cuda_device_name ||
              `Running on ${settings.hardware.resolved_device.toUpperCase()}`
            }
          >
            <Cpu size={12} />
            {settings.hardware.resolved_device.toUpperCase()}
          </span>
        )}
        <button
          id="btn-open-projects"
          type="button"
          className="btn btn-sm"
          onClick={onOpenProjects}
        >
          <FolderOpen size={14} />
          Projects
        </button>
        <button
          id="btn-open-settings"
          type="button"
          className="btn btn-sm"
          onClick={onOpenSettings}
        >
          <Settings size={14} />
          Settings
        </button>
      </div>
    </header>
  );
}
