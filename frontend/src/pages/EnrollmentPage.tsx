import React, { useState, useEffect } from 'react';
import {
  User as UserIcon,
  Upload,
  Mic,
  Trash2,
  Play,
  RotateCcw,
  CheckCircle2,
  AlertCircle,
  Loader2,
  Plus,
  ScanFace,
  Camera,
} from 'lucide-react';
import { useAudioRecorder } from '../hooks/useAudioRecorder';
import { useCamera } from '../hooks/useCamera';
import { VoiceWaveformVisualizer } from '../components/VoiceWaveformVisualizer';
import {
  attachEnrollmentFaceFrames,
  deleteEnrollmentSample,
  enrollFaceOnlyUser,
  finalizeEnrollment,
  getPublicPolicy,
  startEnrollmentSession,
  uploadEnrollmentPhoto,
  uploadEnrollmentSample,
} from '../services/api';
import { AuthMode, EnrollmentSession, SampleSlotInfo, User } from '../types';

interface EnrollmentPageProps {
  prefillUser?: User | null;
  onEnrollmentComplete?: () => void;
}

export const EnrollmentPage: React.FC<EnrollmentPageProps> = ({
  prefillUser = null,
  onEnrollmentComplete,
}) => {
  const [enrollMode, setEnrollMode] = useState<AuthMode>('DUAL');
  const [challengePhrase, setChallengePhrase] = useState<string>('OPEN THE DOOR');

  const [fullName, setFullName] = useState<string>(prefillUser?.full_name || '');
  const [studentId, setStudentId] = useState<string>(prefillUser?.student_id || '');
  const [targetSamples, setTargetSamples] = useState<number>(10);
  const [replaceExisting, setReplaceExisting] = useState<boolean>(Boolean(prefillUser));
  const [photoFile, setPhotoFile] = useState<File | null>(null);
  const [photoPreview, setPhotoPreview] = useState<string | null>(
    prefillUser?.photo_url || null
  );

  // Face multi-frame state (stored encrypted & independent from profile photo)
  const [capturedFaceFrames, setCapturedFaceFrames] = useState<Blob[]>([]);
  const [faceAttachedInSession, setFaceAttachedInSession] = useState<boolean>(false);

  const [session, setSession] = useState<EnrollmentSession | null>(null);
  const [activeSlot, setActiveSlot] = useState<number>(1);
  const [isProcessing, setIsProcessing] = useState<boolean>(false);
  const [isFinalizingModel, setIsFinalizingModel] = useState<boolean>(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [successResult, setSuccessResult] = useState<any | null>(null);
  const [playingSlot, setPlayingSlot] = useState<number | null>(null);

  const { isRecording, audioLevel, countdown, startRecording } = useAudioRecorder();
  const {
    videoRef,
    status: camStatus,
    error: camError,
    startCamera,
    stopCamera,
    captureFrameBurst,
  } = useCamera();

  useEffect(() => {
    getPublicPolicy()
      .then((pol) => {
        if (pol?.voice_challenge_phrase) {
          setChallengePhrase(pol.voice_challenge_phrase);
        }
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (prefillUser) {
      setFullName(prefillUser.full_name);
      setStudentId(prefillUser.student_id);
      setReplaceExisting(true);
      if (prefillUser.photo_url) setPhotoPreview(prefillUser.photo_url);
    }
  }, [prefillUser]);

  // Manage camera when Face enrollment is selected
  useEffect(() => {
    if (enrollMode === 'FACE_ONLY' || enrollMode === 'DUAL') {
      if (!successResult && camStatus === 'idle') {
        startCamera();
      }
    } else if (camStatus === 'ready') {
      stopCamera();
    }
  }, [enrollMode, successResult, camStatus, startCamera, stopCamera]);

  const currentStep = successResult
    ? 4
    : isFinalizingModel
    ? 3
    : session || capturedFaceFrames.length >= 3
    ? 2
    : 1;

  const handlePhotoSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      const file = e.target.files[0];
      setPhotoFile(file);
      setPhotoPreview(URL.createObjectURL(file));
      setErrorMessage(null);
    }
  };

  const handleRemovePhoto = () => {
    setPhotoFile(null);
    setPhotoPreview(null);
  };

  const handleCaptureFaceFrames = async () => {
    setErrorMessage(null);
    setIsProcessing(true);
    try {
      if (camStatus !== 'ready') {
        const ok = await startCamera();
        if (!ok) throw new Error(camError || 'Camera failed to start.');
        await new Promise((r) => setTimeout(r, 400));
      }

      const frames = await captureFrameBurst(5, 180);
      if (frames.length < 3) {
        throw new Error('Could not capture 3+ camera frames.');
      }

      if (session) {
        await attachEnrollmentFaceFrames(session.session_id, frames);
        setFaceAttachedInSession(true);
      }
      setCapturedFaceFrames(frames);
    } catch (err: any) {
      setErrorMessage(`Face frame capture failed: ${err.message}`);
    } finally {
      setIsProcessing(false);
    }
  };

  const handleEnrollFaceOnly = async () => {
    if (!fullName.trim() || !studentId.trim()) {
      setErrorMessage('Please enter both Full Name and Identity ID.');
      return;
    }
    if (capturedFaceFrames.length < 3) {
      setErrorMessage('Capture 5 live webcam frames first.');
      return;
    }

    setErrorMessage(null);
    setIsProcessing(true);
    setIsFinalizingModel(true);
    try {
      const res = await enrollFaceOnlyUser(
        fullName,
        studentId,
        capturedFaceFrames,
        replaceExisting,
        photoFile
      );
      stopCamera();
      setSuccessResult(res);
    } catch (err: any) {
      setErrorMessage(`Face enrollment failed: ${err.message}`);
    } finally {
      setIsProcessing(false);
      setIsFinalizingModel(false);
    }
  };

  const handleStartSession = async (forceReplace: boolean = replaceExisting) => {
    if (!fullName.trim() || !studentId.trim()) {
      setErrorMessage('Please enter both Full Name and Identity ID.');
      return;
    }
    const safeTarget = Math.max(1, Math.min(1000, Number(targetSamples) || 10));
    setErrorMessage(null);
    setIsProcessing(true);

    try {
      const sess = await startEnrollmentSession(fullName, studentId, safeTarget, forceReplace);
      setSession(sess);

      if (photoFile) {
        await uploadEnrollmentPhoto(sess.session_id, photoFile);
      }
      if (enrollMode === 'DUAL' && capturedFaceFrames.length >= 3) {
        await attachEnrollmentFaceFrames(sess.session_id, capturedFaceFrames);
        setFaceAttachedInSession(true);
      }
    } catch (err: any) {
      setErrorMessage(`Failed to start session: ${err.message}`);
    } finally {
      setIsProcessing(false);
    }
  };

  const handleRecordSample = async (targetSlot: number) => {
    if (!session || isRecording || isProcessing) return;

    setErrorMessage(null);
    setActiveSlot(targetSlot);

    try {
      const audioBlob = await startRecording(3.0);
      setIsProcessing(true);

      const res = await uploadEnrollmentSample(session.session_id, targetSlot, audioBlob);

      if (res.success) {
        setSession((prev) => {
          if (!prev) return null;
          const exists = prev.samples.some((s) => s.slot_index === targetSlot);
          const updatedSamples = exists
            ? prev.samples.map((s) => (s.slot_index === targetSlot ? res.sample : s))
            : [...prev.samples, res.sample];
          const newTarget = Math.max(prev.target_samples, targetSlot);
          return {
            ...prev,
            target_samples: newTarget,
            collected_count: res.valid_count,
            is_ready_to_finalize: res.is_ready_to_finalize,
            samples: updatedSamples,
          };
        });

        const totalSlots = Math.max(session.target_samples, targetSlot);
        setActiveSlot(targetSlot < totalSlots ? targetSlot + 1 : 1);
      } else {
        setErrorMessage(res.message);
      }
    } catch (err: any) {
      const msg = err.message || '';
      if (msg.toLowerCase().includes('session not found')) {
        setSession(null);
        setActiveSlot(1);
        setErrorMessage('Session expired. Please start a fresh session.');
      } else {
        setErrorMessage(`Sample capture failed: ${msg}`);
      }
    } finally {
      setIsProcessing(false);
    }
  };

  const handleAddExtraSampleSlot = () => {
    if (!session || isRecording || isProcessing) return;
    const nextIdx = session.samples.length + 1;
    setSession((prev) => {
      if (!prev) return null;
      const newSlot: SampleSlotInfo = {
        slot_index: nextIdx,
        is_valid: false,
        status: 'PENDING',
      };
      return {
        ...prev,
        target_samples: Math.max(prev.target_samples, nextIdx),
        is_ready_to_finalize: false,
        samples: [...prev.samples, newSlot],
      };
    });
    setActiveSlot(nextIdx);
  };

  const handleDeleteSample = async (slotIndex: number) => {
    if (!session) return;
    try {
      await deleteEnrollmentSample(session.session_id, slotIndex);
      setSession((prev) => {
        if (!prev) return null;
        const updated = prev.samples.map((s) =>
          s.slot_index === slotIndex
            ? { ...s, is_valid: false, status: 'PENDING' as const, error_message: undefined }
            : s
        );
        const validCount = updated.filter((s) => s.is_valid).length;
        return {
          ...prev,
          collected_count: validCount,
          is_ready_to_finalize: validCount >= prev.target_samples,
          samples: updated,
        };
      });
      setActiveSlot(slotIndex);
    } catch (err: any) {
      setErrorMessage(`Failed to reset sample: ${err.message}`);
    }
  };

  const handlePlayAudio = (slotIndex: number) => {
    if (!session) return;
    const audioUrl = `/api/enrollment/${session.session_id}/sample/${slotIndex}/audio`;
    const audio = new Audio(audioUrl);
    setPlayingSlot(slotIndex);
    audio.play();
    audio.onended = () => setPlayingSlot(null);
    audio.onerror = () => setPlayingSlot(null);
  };

  const handleFinalize = async () => {
    if (!session || !session.is_ready_to_finalize) return;
    if (!photoFile && !photoPreview && !replaceExisting) {
      setErrorMessage('Please attach a display portrait photograph before completing enrollment.');
      return;
    }

    setErrorMessage(null);
    setIsProcessing(true);
    setIsFinalizingModel(true);

    try {
      if (photoFile) {
        await uploadEnrollmentPhoto(session.session_id, photoFile);
      }
      if (enrollMode === 'DUAL' && capturedFaceFrames.length >= 3 && !faceAttachedInSession) {
        await attachEnrollmentFaceFrames(session.session_id, capturedFaceFrames);
        setFaceAttachedInSession(true);
      }
      const res = await finalizeEnrollment(session.session_id);
      stopCamera();
      setSuccessResult(res);
    } catch (err: any) {
      setErrorMessage(`Biometric model processing failed: ${err.message}`);
    } finally {
      setIsProcessing(false);
      setIsFinalizingModel(false);
    }
  };

  const handleResetWizard = () => {
    setSession(null);
    setFullName('');
    setStudentId('');
    setPhotoFile(null);
    setPhotoPreview(null);
    setCapturedFaceFrames([]);
    setFaceAttachedInSession(false);
    setSuccessResult(null);
    setErrorMessage(null);
    setActiveSlot(1);
    setReplaceExisting(false);
  };

  const steps = [
    { num: 1, title: 'Identity' },
    { num: 2, title: enrollMode === 'FACE_ONLY' ? 'Face Scan' : 'Biometric Capture' },
    { num: 3, title: 'Encoding' },
    { num: 4, title: 'Confirmed' },
  ];

  const validCount = session?.collected_count || 0;
  const currentTarget = session?.target_samples ?? targetSamples;
  const isReady = Boolean(session?.is_ready_to_finalize);

  return (
    <div className="space-y-6">
      {/* Header + Stepper */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4 pb-4 border-b border-white/[0.055]">
        <div>
          <h2 className="text-lg font-semibold text-[#F2F3F5]">Enroll Biometric Identity</h2>
          <p className="text-xs text-[#929BA7] mt-0.5">
            Enroll facial biometrics via live webcam and/or voiceprint for "{challengePhrase}"
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {steps.map((st) => {
            const done = currentStep > st.num;
            const active = currentStep === st.num;
            return (
              <div
                key={st.num}
                className={`flex items-center space-x-2 px-3 py-1 rounded-lg border text-xs ${
                  done
                    ? 'bg-[#27C78B]/10 border-[#27C78B]/30 text-[#27C78B]'
                    : active
                    ? 'bg-[#F59E0B]/10 border-[#F59E0B]/35 text-[#F2F3F5]'
                    : 'bg-[#11151B] border-white/[0.055] text-[#626D79]'
                }`}
              >
                <span className="font-mono text-[11px] font-semibold">0{st.num}</span>
                <span>{st.title}</span>
              </div>
            );
          })}
        </div>
      </div>

      {errorMessage && (
        <div className="bg-[#F04452]/10 border border-[#F04452]/30 text-[#F04452] px-4 py-3 rounded-xl flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs">
          <div className="flex items-center space-x-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{errorMessage}</span>
          </div>
          {errorMessage.includes('already registered') && !session && (
            <button
              onClick={() => {
                setReplaceExisting(true);
                if (enrollMode === 'FACE_ONLY') {
                  handleEnrollFaceOnly();
                } else {
                  handleStartSession(true);
                }
              }}
              disabled={isProcessing}
              className="px-3 py-1.5 rounded-lg bg-[#F59E0B] hover:bg-[#FF8A26] text-[#090B0F] font-semibold text-xs shrink-0 cursor-pointer"
            >
              Update Existing User
            </button>
          )}
        </div>
      )}

      {successResult ? (
        <div className="max-w-xl mx-auto bg-[#11151B] border border-[#27C78B]/30 rounded-2xl p-8 text-center space-y-6">
          <CheckCircle2 className="w-10 h-10 text-[#27C78B] mx-auto" />
          <div>
            <h3 className="text-xl font-semibold text-[#F2F3F5]">Identity Enrolled</h3>
            <p className="text-xs text-[#929BA7] mt-1">{successResult.message}</p>
          </div>

          <div className="bg-[#090B0F] border border-white/[0.055] rounded-xl p-4 flex items-center space-x-4 text-left">
            {successResult.user?.photo_url ? (
              <img
                src={`${successResult.user.photo_url}?t=${Date.now()}`}
                alt={successResult.user.full_name}
                className="w-20 h-24 object-cover rounded-lg border border-[#27C78B]/40"
              />
            ) : (
              <div className="w-20 h-24 rounded-lg bg-[#171D25] flex items-center justify-center text-[#626D79]">
                <UserIcon className="w-7 h-7" />
              </div>
            )}

            <div className="space-y-1 text-xs">
              <div className="text-base font-semibold text-[#F2F3F5]">
                {successResult.user?.full_name}
              </div>
              <div className="font-mono text-[#F59E0B]">ID {successResult.user?.student_id}</div>
              <div className="text-[#929BA7]">
                Voice: {successResult.user?.has_voice ? `${successResult.user?.sample_count} samples` : 'No'} ·{' '}
                Face: {successResult.user?.has_face ? `${successResult.user?.face_sample_count} frames` : 'No'} ·{' '}
                Consistency:{' '}
                <span className="text-[#27C78B]">
                  {(successResult.mean_consistency * 100).toFixed(1)}%
                </span>
              </div>
            </div>
          </div>

          <div className="flex flex-col sm:flex-row items-center justify-center gap-3">
            <button
              onClick={handleResetWizard}
              className="inline-flex items-center space-x-2 px-4 py-2 rounded-lg bg-[#171D25] hover:bg-[#1C232D] text-[#F2F3F5] border border-white/[0.06] text-xs font-medium cursor-pointer"
            >
              <RotateCcw className="w-3.5 h-3.5" />
              <span>Enroll Another</span>
            </button>

            {onEnrollmentComplete && (
              <button
                onClick={onEnrollmentComplete}
                className="px-4 py-2 rounded-lg bg-[#27C78B] text-[#090B0F] text-xs font-semibold cursor-pointer"
              >
                View Identities
              </button>
            )}
          </div>
        </div>
      ) : isFinalizingModel ? (
        <div className="max-w-lg mx-auto bg-[#11151B] border border-white/[0.055] rounded-2xl p-10 text-center space-y-4">
          <Loader2 className="w-8 h-8 text-[#F59E0B] animate-spin mx-auto" />
          <div className="text-base font-semibold text-[#F2F3F5]">Encoding Encrypted Biometrics</div>
          <p className="text-xs text-[#929BA7]">
            Generating encrypted facial and/or voice templates...
          </p>
        </div>
      ) : (
        <div className="bg-[#11151B] border border-white/[0.055] rounded-2xl overflow-hidden grid grid-cols-1 lg:grid-cols-12">
          {/* Left: Personal Identity + Face Capture */}
          <div className="lg:col-span-5 p-6 space-y-5 lg:border-r border-white/[0.055]">
            <h3 className="text-xs font-mono uppercase tracking-wider text-[#929BA7]">
              Step 1 · Identity & Modalities
            </h3>

            {/* Enrollment Modality Selector */}
            <div className="grid grid-cols-3 gap-1.5">
              {(
                [
                  { id: 'DUAL', label: 'Dual (Face+Voice)' },
                  { id: 'VOICE_ONLY', label: 'Voice Only' },
                  { id: 'FACE_ONLY', label: 'Face Only' },
                ] as { id: AuthMode; label: string }[]
              ).map((m) => (
                <button
                  key={m.id}
                  type="button"
                  disabled={!!session}
                  onClick={() => setEnrollMode(m.id)}
                  className={`py-2 px-2 rounded-lg text-[11px] font-medium border cursor-pointer disabled:opacity-50 ${
                    enrollMode === m.id
                      ? 'bg-[#F59E0B] border-[#F59E0B] text-[#090B0F] font-semibold'
                      : 'bg-[#090B0F] border-white/[0.06] text-[#929BA7] hover:text-white'
                  }`}
                >
                  {m.label}
                </button>
              ))}
            </div>

            <div className="space-y-4">
              <div>
                <label className="block text-xs text-[#929BA7] mb-1.5">Full Name</label>
                <input
                  type="text"
                  disabled={!!session}
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="Full Name"
                  className="w-full bg-[#090B0F] border border-white/[0.07] rounded-lg px-3.5 py-2 text-sm text-[#F2F3F5] focus:outline-none focus:border-[#F59E0B] disabled:opacity-50"
                />
              </div>

              <div>
                <label className="block text-xs text-[#929BA7] mb-1.5">Identity ID</label>
                <input
                  type="text"
                  disabled={!!session}
                  value={studentId}
                  onChange={(e) => setStudentId(e.target.value)}
                  placeholder="e.g. 29"
                  className="w-full bg-[#090B0F] border border-white/[0.07] rounded-lg px-3.5 py-2 text-sm text-[#F2F3F5] font-mono focus:outline-none focus:border-[#F59E0B] disabled:opacity-50"
                />
              </div>

              {enrollMode !== 'FACE_ONLY' && (
                <div>
                  <label className="block text-xs text-[#929BA7] mb-1.5">
                    Voice Samples Count
                  </label>
                  <div className="flex flex-wrap gap-1.5 mb-2">
                    {[10, 20, 30, 50].map((preset) => (
                      <button
                        key={preset}
                        type="button"
                        disabled={!!session}
                        onClick={() => setTargetSamples(preset)}
                        className={`px-2.5 py-1 rounded-md text-xs font-mono border cursor-pointer disabled:opacity-50 ${
                          targetSamples === preset
                            ? 'bg-[#F59E0B] border-[#F59E0B] text-[#090B0F] font-semibold'
                            : 'bg-[#090B0F] border-white/[0.06] text-[#929BA7] hover:text-white'
                        }`}
                      >
                        {preset}
                      </button>
                    ))}
                  </div>
                  <input
                    type="number"
                    min={1}
                    max={1000}
                    disabled={!!session}
                    value={targetSamples}
                    onChange={(e) =>
                      setTargetSamples(Math.max(1, parseInt(e.target.value || '1', 10)))
                    }
                    className="w-full bg-[#090B0F] border border-white/[0.07] rounded-lg px-3.5 py-2 text-xs text-[#F2F3F5] font-mono focus:outline-none focus:border-[#F59E0B] disabled:opacity-50"
                  />
                </div>
              )}

              <div>
                <label className="block text-xs text-[#929BA7] mb-1.5">
                  Display Portrait (UI Badge Only)
                </label>
                <div className="flex items-center space-x-4">
                  {photoPreview ? (
                    <div className="relative w-16 h-20 rounded-lg overflow-hidden border border-[#27C78B]/40 bg-[#090B0F] shrink-0">
                      <img src={photoPreview} alt="Preview" className="w-full h-full object-cover" />
                      <button
                        onClick={handleRemovePhoto}
                        className="absolute top-1 right-1 bg-[#F04452] text-white p-1 rounded cursor-pointer"
                      >
                        <Trash2 className="w-3 h-3" />
                      </button>
                    </div>
                  ) : (
                    <label className="w-16 h-20 rounded-lg border border-dashed border-white/[0.15] hover:border-[#F59E0B] bg-[#090B0F] flex flex-col items-center justify-center cursor-pointer text-center p-2 shrink-0">
                      <Upload className="w-4 h-4 text-[#929BA7] mb-1" />
                      <span className="text-[10px] text-[#929BA7]">Upload</span>
                      <input
                        type="file"
                        accept="image/png,image/jpeg,image/webp"
                        onChange={handlePhotoSelect}
                        className="hidden"
                      />
                    </label>
                  )}
                  <span className="text-[11px] text-[#626D79]">
                    Separate from encrypted live webcam biometrics.
                  </span>
                </div>
              </div>

              {!session && (
                <label className="flex items-center space-x-2 text-xs text-[#929BA7] cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={replaceExisting}
                    onChange={(e) => setReplaceExisting(e.target.checked)}
                    className="rounded border-white/20 bg-[#090B0F] accent-[#F59E0B]"
                  />
                  <span>Update if Identity ID already exists</span>
                </label>
              )}

              {enrollMode !== 'FACE_ONLY' && !session && (
                <button
                  onClick={() => handleStartSession()}
                  disabled={isProcessing || !fullName.trim() || !studentId.trim()}
                  className="w-full py-2.5 rounded-lg text-xs font-semibold bg-[#F59E0B] hover:bg-[#FF8A26] text-[#090B0F] transition-colors cursor-pointer disabled:opacity-40"
                >
                  Start Voice Enrollment Session
                </button>
              )}
              {session && (
                <div className="text-xs font-mono text-[#27C78B]">
                  Session Active: {session.full_name} (ID {session.student_id})
                </div>
              )}
            </div>
          </div>

          {/* Right: Face Camera Capture + Voice Sample Slots */}
          <div className="lg:col-span-7 p-6 space-y-5 flex flex-col justify-between border-t lg:border-t-0 border-white/[0.055]">
            {/* Camera Face Enrollment Section */}
            {(enrollMode === 'FACE_ONLY' || enrollMode === 'DUAL') && (
              <div className="bg-[#090B0F] border border-white/[0.06] rounded-xl p-4 space-y-3">
                <div className="flex items-center justify-between">
                  <div className="flex items-center space-x-2 text-xs font-mono text-[#F2F3F5]">
                    <ScanFace className="w-4 h-4 text-[#F59E0B]" />
                    <span>LIVE FACE BIOMETRIC CAPTURE</span>
                  </div>
                  <span
                    className={`text-[11px] font-mono ${
                      capturedFaceFrames.length >= 3 ? 'text-[#27C78B]' : 'text-[#929BA7]'
                    }`}
                  >
                    {capturedFaceFrames.length >= 3
                      ? `${capturedFaceFrames.length} Frames Ready`
                      : 'Capture Required'}
                  </span>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-12 gap-3 items-center">
                  <div className="sm:col-span-7 relative aspect-[16/9] rounded-lg overflow-hidden bg-[#11151B] border border-white/[0.06]">
                    <video
                      ref={videoRef}
                      autoPlay
                      playsInline
                      muted
                      className="w-full h-full object-cover"
                    />
                    {camStatus !== 'ready' && (
                      <div className="absolute inset-0 flex items-center justify-center text-[11px] text-[#929BA7] p-3 text-center">
                        {camError || 'Starting webcam...'}
                      </div>
                    )}
                  </div>

                  <div className="sm:col-span-5 space-y-2.5">
                    <p className="text-[11px] text-[#929BA7]">
                      Captures 5 live webcam frames to compute an encrypted 128-d facial identity centroid.
                    </p>
                    <button
                      type="button"
                      onClick={handleCaptureFaceFrames}
                      disabled={camStatus !== 'ready' || isProcessing}
                      className="w-full py-2 px-3 rounded-lg text-xs font-semibold bg-[#171D25] hover:bg-[#1C232D] border border-[#F59E0B]/35 text-[#F59E0B] cursor-pointer disabled:opacity-40 inline-flex items-center justify-center space-x-1.5"
                    >
                      <Camera className="w-3.5 h-3.5" />
                      <span>
                        {capturedFaceFrames.length >= 3 ? 'Re-capture 5 Frames' : 'Capture 5 Face Frames'}
                      </span>
                    </button>
                  </div>
                </div>
              </div>
            )}

            {/* Voice Sample Capture Slots (Voice Only / Dual) */}
            {enrollMode !== 'FACE_ONLY' ? (
              <div className="space-y-4">
                <div className="flex items-center justify-between">
                  <h3 className="text-xs font-mono uppercase tracking-wider text-[#929BA7]">
                    Step 2 · Voice Enrollment ({validCount}/{currentTarget})
                  </h3>
                  {session && (
                    <button
                      onClick={handleAddExtraSampleSlot}
                      disabled={isRecording || isProcessing}
                      className="inline-flex items-center space-x-1 text-xs font-mono px-2.5 py-1 rounded-md bg-[#171D25] hover:bg-[#1C232D] border border-white/[0.06] text-[#F59E0B] cursor-pointer disabled:opacity-40"
                    >
                      <Plus className="w-3 h-3" />
                      <span>Add Sample</span>
                    </button>
                  )}
                </div>

                <div className="w-full h-1 bg-[#090B0F] rounded-full overflow-hidden">
                  <div
                    className="bg-[#F59E0B] h-full transition-all duration-300 rounded-full"
                    style={{ width: `${Math.min(100, (validCount / currentTarget) * 100)}%` }}
                  />
                </div>

                <div className="bg-[#090B0F] border border-white/[0.055] rounded-xl p-4 space-y-3">
                  <div className="flex items-center space-x-3.5">
                    <button
                      disabled={!session || isRecording || isProcessing}
                      onClick={() => handleRecordSample(activeSlot)}
                      className={`w-12 h-12 rounded-xl flex items-center justify-center transition-colors cursor-pointer shrink-0 ${
                        isRecording
                          ? 'bg-[#FF8A26] text-[#090B0F]'
                          : !session
                          ? 'bg-[#171D25] text-[#626D79] cursor-not-allowed'
                          : 'bg-[#F59E0B] hover:bg-[#FF8A26] text-[#090B0F]'
                      }`}
                    >
                      <Mic className={`w-5 h-5 ${isRecording ? 'animate-pulse' : ''}`} />
                    </button>

                    <div>
                      <div className="text-sm font-semibold text-[#F2F3F5]">
                        {isRecording
                          ? `Recording Sample #${activeSlot} (${countdown.toFixed(1)}s)`
                          : isProcessing
                          ? 'Validating Voice Sample...'
                          : `Record Sample #${activeSlot}`}
                      </div>
                      <div className="text-xs text-[#929BA7]">
                        {!session ? 'Start Voice Session in Step 1 first.' : `Speak "${challengePhrase}" clearly.`}
                      </div>
                    </div>
                  </div>

                  <VoiceWaveformVisualizer
                    isListening={isRecording}
                    isProcessing={isProcessing}
                    audioLevel={audioLevel}
                  />
                </div>

                <div className="space-y-2 max-h-[240px] overflow-y-auto pr-1">
                  {Array.from({ length: currentTarget }, (_, i) => i + 1).map((slotIdx) => {
                    const sample = session?.samples.find((s) => s.slot_index === slotIdx);
                    const isValid = sample?.is_valid;
                    const isError = sample?.status === 'ERROR';
                    const isCurrent = activeSlot === slotIdx;

                    return (
                      <div
                        key={slotIdx}
                        className={`px-3.5 py-2.5 rounded-lg border flex items-center justify-between ${
                          isValid
                            ? 'bg-[#090B0F] border-[#27C78B]/25'
                            : isError
                            ? 'bg-[#F04452]/5 border-[#F04452]/30'
                            : isCurrent
                            ? 'bg-[#090B0F] border-[#F59E0B]/40'
                            : 'bg-[#090B0F]/60 border-white/[0.045]'
                        }`}
                      >
                        <div className="flex items-center space-x-3 min-w-0">
                          <span
                            className={`w-6 h-6 rounded text-[11px] font-mono font-semibold flex items-center justify-center shrink-0 ${
                              isValid
                                ? 'bg-[#27C78B]/15 text-[#27C78B]'
                                : isError
                                ? 'bg-[#F04452]/15 text-[#F04452]'
                                : 'bg-[#171D25] text-[#929BA7]'
                            }`}
                          >
                            {slotIdx}
                          </span>

                          <div className="min-w-0">
                            <div className="text-xs font-medium text-[#F2F3F5] truncate">
                              Sample {slotIdx}
                              {isValid && (
                                <span className="ml-2 font-mono text-[11px] text-[#27C78B]">
                                  · Verified ({sample?.duration_sec}s · SNR {sample?.snr_db} dB)
                                </span>
                              )}
                              {isError && (
                                <span className="ml-2 font-mono text-[11px] text-[#F04452]">
                                  · {sample?.error_message}
                                </span>
                              )}
                            </div>
                          </div>
                        </div>

                        <div className="flex items-center space-x-1.5 shrink-0 ml-2">
                          {isValid ? (
                            <>
                              <button
                                onClick={() => handlePlayAudio(slotIdx)}
                                className="p-1.5 rounded bg-[#171D25] hover:bg-[#1C232D] text-[#F59E0B] cursor-pointer"
                                title="Play audio"
                              >
                                <Play
                                  className={`w-3.5 h-3.5 ${playingSlot === slotIdx ? 'animate-pulse' : ''}`}
                                />
                              </button>
                              <button
                                onClick={() => handleDeleteSample(slotIdx)}
                                className="p-1.5 rounded bg-[#171D25] hover:bg-[#F04452]/15 text-[#F04452] cursor-pointer"
                                title="Remove & re-record"
                              >
                                <Trash2 className="w-3.5 h-3.5" />
                              </button>
                            </>
                          ) : (
                            session && (
                              <button
                                onClick={() => handleRecordSample(slotIdx)}
                                disabled={isRecording || isProcessing}
                                className="px-2.5 py-1 rounded text-[11px] font-mono bg-[#171D25] hover:bg-[#1C232D] text-[#F59E0B] cursor-pointer disabled:opacity-40"
                              >
                                Record
                              </button>
                            )
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>

                <button
                  onClick={handleFinalize}
                  disabled={
                    !isReady ||
                    isProcessing ||
                    (enrollMode === 'DUAL' && capturedFaceFrames.length < 3)
                  }
                  className="w-full py-2.5 rounded-lg text-xs font-semibold uppercase tracking-wider bg-[#27C78B] hover:bg-[#22B57E] disabled:bg-[#171D25] disabled:text-[#626D79] text-[#090B0F] transition-colors cursor-pointer"
                >
                  {enrollMode === 'DUAL' && capturedFaceFrames.length < 3
                    ? 'Capture 5 Face Frames & Voice Samples to Finalize'
                    : isReady
                    ? 'Complete Enrollment'
                    : `Capture ${currentTarget} Valid Voice Samples to Finalize`}
                </button>
              </div>
            ) : (
              <button
                onClick={handleEnrollFaceOnly}
                disabled={
                  capturedFaceFrames.length < 3 ||
                  isProcessing ||
                  !fullName.trim() ||
                  !studentId.trim()
                }
                className="w-full py-3 rounded-lg text-xs font-semibold uppercase tracking-wider bg-[#27C78B] hover:bg-[#22B57E] disabled:bg-[#171D25] disabled:text-[#626D79] text-[#090B0F] transition-colors cursor-pointer"
              >
                {capturedFaceFrames.length >= 3
                  ? 'Complete Face-Only Enrollment'
                  : 'Capture 5 Face Frames Above to Enroll'}
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
