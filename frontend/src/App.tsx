import { useCallback, useEffect, useState } from "react";
import { api } from "./api/client";
import { ProjectsDrawer } from "./components/ProjectsDrawer";
import { SettingsModal } from "./components/SettingsModal";
import { Step1SourceTrim } from "./components/Step1SourceTrim";
import { Step2Processing } from "./components/Step2Processing";
import { Step3Editor } from "./components/Step3Editor";
import { Step4Export } from "./components/Step4Export";
import { WizardHeader, type WizardStep } from "./components/WizardHeader";
import type { Project, ProjectSummary, SettingsResponse } from "./types/project";

export function App() {
  const [settings, setSettings] = useState<SettingsResponse | null>(null);
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [project, setProject] = useState<Project | null>(null);
  const [step, setStep] = useState<WizardStep>(1);
  const [focusClipId, setFocusClipId] = useState<string | null>(null);
  const [showSettings, setShowSettings] = useState(false);
  const [showProjects, setShowProjects] = useState(false);
  const [bootError, setBootError] = useState<string | null>(null);

  const refreshProjectList = useCallback(async () => {
    try {
      const list = await api.listProjects();
      setProjects(list);
      return list;
    } catch {
      return [];
    }
  }, []);

  const createNewProject = useCallback(async () => {
    const created = await api.createProject();
    setProject(created);
    setStep(1);
    await refreshProjectList();
  }, [refreshProjectList]);

  useEffect(() => {
    let active = true;
    const init = async () => {
      try {
        const [loadedSettings, list] = await Promise.all([
          api.getSettings(),
          api.listProjects(),
        ]);
        if (!active) return;
        setSettings(loadedSettings);
        setProjects(list);

        if (list.length > 0) {
          const latest = await api.getProject(list[0].id);
          if (!active) return;
          setProject(latest);
          if (latest.has_trimmed_video && latest.has_original_audio) {
            setStep(3);
          } else {
            setStep(1);
          }
        } else {
          const created = await api.createProject();
          if (!active) return;
          setProject(created);
          setStep(1);
          await refreshProjectList();
        }
      } catch (err) {
        if (!active) return;
        setBootError(
          err instanceof Error
            ? err.message
            : "Could not reach backend API on http://127.0.0.1:8000"
        );
      }
    };
    void init();
    return () => {
      active = false;
    };
  }, [refreshProjectList]);

  const handleProjectUpdated = useCallback(
    (next: Project) => {
      setProject(next);
      void refreshProjectList();
    },
    [refreshProjectList]
  );

  const handleSelectProject = async (projectId: string) => {
    const loaded = await api.getProject(projectId);
    setProject(loaded);
    if (loaded.has_trimmed_video && loaded.has_original_audio) {
      setStep(3);
    } else if (loaded.status === "ingested") {
      setStep(1);
    } else {
      setStep(1);
    }
  };

  const handleDeleteProject = async (projectId: string) => {
    await api.deleteProject(projectId);
    const remaining = await refreshProjectList();
    if (project?.id === projectId) {
      if (remaining.length > 0) {
        await handleSelectProject(remaining[0].id);
      } else {
        await createNewProject();
      }
    }
  };

  const handleImportedPack = (imported: Project) => {
    handleProjectUpdated(imported);
    setStep(3);
  };

  const handleJumpToClip = (clipId: string) => {
    setFocusClipId(clipId);
    setStep(3);
  };

  return (
    <div className="app-shell">
      <WizardHeader
        currentStep={step}
        project={project}
        settings={settings}
        onSelectStep={setStep}
        onOpenProjects={() => setShowProjects(true)}
        onOpenSettings={() => setShowSettings(true)}
      />

      <main className="studio-main">
        {bootError ? (
          <div className="alert alert-error">
            <div>
              <strong>Backend unavailable:</strong> {bootError}
              <div className="small" style={{ marginTop: 4 }}>
                Start the FastAPI backend with{" "}
                <code className="mono">uvicorn dubpack.main:app --reload</code> inside{" "}
                <code className="mono">backend/</code>.
              </div>
            </div>
          </div>
        ) : !project ? (
          <div className="panel muted">Loading studio workspace...</div>
        ) : (
          <>
            {step === 1 && (
              <Step1SourceTrim
                project={project}
                onProjectUpdated={handleProjectUpdated}
                onContinueToProcess={() => setStep(2)}
                onPreparedManual={(ready) => {
                  handleProjectUpdated(ready);
                  setStep(3);
                }}
                onImportedPack={handleImportedPack}
              />
            )}

            {step === 2 && (
              <Step2Processing
                project={project}
                settings={settings}
                onProjectUpdated={handleProjectUpdated}
                onOpenSettings={() => setShowSettings(true)}
                onContinueToEditor={() => setStep(3)}
              />
            )}

            {step === 3 && (
              <Step3Editor
                project={project}
                focusClipId={focusClipId}
                onClearFocusClip={() => setFocusClipId(null)}
                onProjectUpdated={handleProjectUpdated}
                onContinueToExport={() => setStep(4)}
              />
            )}

            {step === 4 && (
              <Step4Export
                project={project}
                settings={settings}
                onProjectUpdated={handleProjectUpdated}
                onJumpToClip={handleJumpToClip}
              />
            )}
          </>
        )}
      </main>

      {showSettings && settings && (
        <SettingsModal
          settings={settings}
          onClose={() => setShowSettings(false)}
          onUpdated={setSettings}
        />
      )}

      {showProjects && (
        <ProjectsDrawer
          projects={projects}
          activeProjectId={project?.id ?? null}
          onClose={() => setShowProjects(false)}
          onSelectProject={(id) => void handleSelectProject(id)}
          onNewProject={() => void createNewProject()}
          onDeleteProject={(id) => void handleDeleteProject(id)}
          onImportedProject={handleImportedPack}
        />
      )}
    </div>
  );
}

export default App;
