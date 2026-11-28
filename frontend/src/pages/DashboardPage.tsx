import React, { useState, useEffect, useCallback } from 'react';
import { ChevronDown, ChevronRight } from 'lucide-react';
import { SecurityDoorStage } from '../components/SecurityDoorStage';
import { LiveIdentityCard } from '../components/LiveIdentityCard';
import { ManualDoorLockControl } from '../components/ManualDoorLockControl';
import { useAudioRecorder } from '../hooks/useAudioRecorder';
import { useCamera } from '../hooks/useCamera';
import {
  getPublicPolicy,
  getSystemStats,
  startAuthSession,
  verifyFaceAccess,
  verifyVoiceAccess,
} from '../services/api';
import { HardwareStatus, PublicPolicy, SystemStats, VerificationResult } from '../types';

interface DashboardPageProps {
  hardwareStatus?: HardwareStatus | null;
  lastWsEvent?: any;
  persistedAuthResult?: VerificationResult | null;
  onAuthResultChange?: (result: VerificationResult | null) => void;
}

export const DashboardPage: React.FC<DashboardPageProps> = ({
  hardwareStatus,
  lastWsEvent,
  persistedAuthResult = null,
  onAuthResultChange,
}) => {
  const [stats, setStats] = useState<SystemStats | null>(null);
  const [policy, setPolicy] = useState<PublicPolicy | null>(null);
  const [localAuthResult, setLocalAuthResult] = useState<VerificationResult | null>(
    persistedAuthResult
  );
  const [authTimestamp, setAuthTimestamp] = useState<string | null>(null);
  const [isProcessing, setIsProcessing] = useState<boolean>(false);
  const [facePhaseLabel, setFacePhaseLabel] = useState<string>('');
  const [dualSessionId, setDualSessionId] = useState<string | null>(null);
  const [dualRemainingSec, setDualRemainingSec] = useState<number>(0);
  const [showAdvanced, setShowAdvanced] = useState<boolean>(false);
  const [uartSnippet, setUartSnippet] = useState<string[]>([]);

  const authResult = persistedAuthResult ?? localAuthResult;

  const setAuthResult = useCallback(
    (res: VerificationResult | null) => {
      setLocalAuthResult(res);
      setAuthTimestamp(res ? new Date().toLocaleTimeString() : null);
      if (onAuthResultChange) onAuthResultChange(res);
    },
    [onAuthResultChange]
  );

  const { isRecording, audioLevel, countdown, startRecording } = useAudioRecorder();
  const {
    videoRef,
    status: cameraStatus,
    error: cameraError,
    isActive: isCameraReady,
    startCamera,
    stopCamera,
    captureFrameBurst,
  } = useCamera(policy?.preferred_camera_id);

  const loadDashboardData = useCallback(async () => {
    try {
      const [st, pol] = await Promise.all([getSystemStats(), getPublicPolicy()]);
      setStats(st);
      setPolicy(pol);
    } catch {
      // ignore transient polling error
    }
  }, []);

  useEffect(() => {
    loadDashboardData();
    const interval = setInterval(loadDashboardData, 5000);
    return () => clearInterval(interval);
  }, [loadDashboardData]);

  // Manage webcam lifecycle strictly according to active server auth_mode
  useEffect(() => {
    const mode = policy?.auth_mode;
    const needsCam = mode === 'FACE_ONLY' || mode === 'DUAL';
    const isStepDone = authResult?.decision === 'FACE_STEP_VERIFIED' && Boolean(dualSessionId);
    const isGranted = authResult?.decision === 'GRANTED';

    if (needsCam && !isStepDone && !isGranted) {
      if (cameraStatus === 'idle') {
        startCamera(policy?.preferred_camera_id);
      }
    } else if (!needsCam && isCameraReady) {
      stopCamera();
    }
  }, [
    policy?.auth_mode,
    policy?.preferred_camera_id,
    authResult?.decision,
    dualSessionId,
    cameraStatus,
    isCameraReady,
    startCamera,
    stopCamera,
  ]);

  // Countdown timer for DUAL mode step-1 -> step-2 session timeout
  useEffect(() => {
    if (!dualSessionId || dualRemainingSec <= 0) return;
    const timer = setInterval(() => {
      setDualRemainingSec((prev) => {
        if (prev <= 1) {
          setDualSessionId(null);
          return 0;
        }
        return prev - 1;
      });
    }, 1000);
    return () => clearInterval(timer);
  }, [dualSessionId, dualRemainingSec]);

  useEffect(() => {
    if (!lastWsEvent) return;

    if (lastWsEvent.event === 'SERIAL_LOG_ENTRY') {
      setUartSnippet((prev) => [...prev.slice(-14), lastWsEvent.data.message]);
    } else if (lastWsEvent.event === 'ACCESS_GRANTED') {
      const d = lastWsEvent.data;
      setDualSessionId(null);
      setDualRemainingSec(0);
      setAuthResult({
        access_granted: true,
        decision: 'GRANTED',
        auth_mode: d.auth_mode || policy?.auth_mode,
        speaker_name: d.speaker_name,
        student_id: d.student_id,
        user_id: d.user_id,
        photo_url: d.photo_url ? `${d.photo_url}?t=${Date.now()}` : undefined,
        recognized_command: d.command || policy?.voice_challenge_phrase || 'OPEN THE DOOR',
        command_confidence: 0.95,
        similarity_score: d.score || d.similarity_score || 0.0,
        similarity_threshold: policy?.similarity_threshold ?? 0.7,
        door_state: d.door_state || 'UNLOCKED',
        command_sent: true,
        hardware_ack: d.hardware_ack || 'ACK:OPEN',
        hardware_acknowledged: Boolean(d.hardware_acknowledged ?? true),
        is_simulated: Boolean(d.is_simulated),
        message: `Authorized via ${d.auth_mode || 'biometrics'}.`,
      });
      loadDashboardData();
    } else if (lastWsEvent.event === 'ACCESS_DENIED') {
      const d = lastWsEvent.data;
      setAuthResult({
        access_granted: false,
        decision: d.decision || (d.is_locked_out ? 'LOCKED_OUT' : 'DENIED'),
        reason_code: d.reason_code,
        auth_mode: d.auth_mode || policy?.auth_mode,
        speaker_name: 'UNKNOWN USER',
        recognized_command: d.command || 'NONE',
        command_confidence: 0.0,
        similarity_score: d.similarity_score || 0.0,
        similarity_threshold: policy?.similarity_threshold ?? 0.7,
        face_result: d.face_result,
        voice_result: d.voice_result,
        liveness_status: d.liveness_status,
        door_state: hardwareStatus?.door_state || 'LOCKED',
        photo_url: undefined, // NEVER display photos on denial
        message: d.reason || 'Authentication attempt rejected.',
        lockout_remaining_seconds: d.lockout_remaining_seconds,
      });
      loadDashboardData();
    }
  }, [lastWsEvent, policy, hardwareStatus?.door_state, setAuthResult, loadDashboardData]);

  const handleResetSession = () => {
    setDualSessionId(null);
    setDualRemainingSec(0);
    setAuthResult(null);
    setFacePhaseLabel('');
  };

  const handleFaceAccessAttempt = async () => {
    if (isRecording || isProcessing || hardwareStatus?.lockout_active) return;

    setIsProcessing(true);
    setFacePhaseLabel('CAMERA INITIALIZING');
    try {
      if (!isCameraReady) {
        const ok = await startCamera(policy?.preferred_camera_id);
        if (!ok) {
          throw new Error(cameraError || 'Webcam failed to start.');
        }
        // Give camera hardware auto-exposure a brief moment
        await new Promise((r) => setTimeout(r, 450));
      }

      setFacePhaseLabel('CAPTURING LIVE FRAMES');
      const sess = await startAuthSession();
      const frames = await captureFrameBurst(5, 170);
      if (frames.length < 2) {
        throw new Error('Could not capture enough live camera frames.');
      }

      setFacePhaseLabel('ANALYZING BIOMETRICS & LIVENESS');
      const result = await verifyFaceAccess(frames, sess.session_id);

      const safeResult: VerificationResult =
        result.decision === 'GRANTED' && result.photo_url
          ? { ...result, photo_url: `${result.photo_url}?t=${Date.now()}` }
          : result.decision === 'FACE_STEP_VERIFIED'
            ? {
              ...result,
              photo_url: result.photo_url ? `${result.photo_url}?t=${Date.now()}` : undefined,
            }
            : { ...result, photo_url: undefined };

      setAuthResult(safeResult);

      if (result.decision === 'FACE_STEP_VERIFIED' && result.session_id) {
        setDualSessionId(result.session_id);
        setDualRemainingSec(sess.expires_in_seconds || 25);
      } else {
        setDualSessionId(null);
        setDualRemainingSec(0);
      }

      loadDashboardData();
    } catch (err: any) {
      setDualSessionId(null);
      setAuthResult({
        access_granted: false,
        decision: 'DENIED',
        reason_code: 'CAMERA_CAPTURE_ERROR',
        speaker_name: 'UNKNOWN USER',
        recognized_command: 'NONE',
        command_confidence: 0,
        similarity_score: 0,
        similarity_threshold: policy?.face_similarity_threshold ?? 0.42,
        door_state: hardwareStatus?.door_state || 'LOCKED',
        message: `Face authentication error: ${err.message}`,
      });
    } finally {
      setIsProcessing(false);
      setFacePhaseLabel('');
    }
  };

  const handleVoiceAccessAttempt = async () => {
    if (isRecording || isProcessing || hardwareStatus?.lockout_active) return;
    try {
      const audioBlob = await startRecording(3.0);
      setIsProcessing(true);
      setFacePhaseLabel('VERIFYING VOICE & PHRASE');

      const result = await verifyVoiceAccess(audioBlob, dualSessionId || undefined);
      setDualSessionId(null);
      setDualRemainingSec(0);

      const cleanResult: VerificationResult =
        result.decision === 'GRANTED' && result.photo_url
          ? { ...result, photo_url: `${result.photo_url}?t=${Date.now()}` }
          : { ...result, photo_url: undefined };

      setAuthResult(cleanResult);
      loadDashboardData();
    } catch (err: any) {
      setDualSessionId(null);
      setAuthResult({
        access_granted: false,
        decision: 'DENIED',
        speaker_name: 'UNKNOWN USER',
        recognized_command: 'NONE',
        command_confidence: 0,
        similarity_score: 0,
        similarity_threshold: policy?.similarity_threshold ?? 0.7,
        door_state: hardwareStatus?.door_state || 'LOCKED',
        message: `Verification failed: ${err.message}`,
      });
    } finally {
      setIsProcessing(false);
      setFacePhaseLabel('');
    }
  };

  const isConnected = hardwareStatus?.connected ?? false;
  const isMock = hardwareStatus?.is_mock ?? false;
  const isLockout = hardwareStatus?.lockout_active ?? false;
  const doorState = hardwareStatus?.door_state || 'LOCKED';

  const systemStatusText = isLockout
    ? 'Lockout'
    : !isConnected
      ? 'Offline'
      : isMock
        ? 'Simulated'
        : 'Operational';

  const systemDotColor =
    isLockout || !isConnected ? 'bg-[#F04452]' : isMock ? 'bg-[#F59E0B]' : 'bg-[#27C78B]';

  return (
    <div className="space-y-4">
      {/* PRIMARY UNIFIED HERO: Door (58%) + Live Authentication Panel (42%) */}
      <section className="bg-[#11151B] border border-white/[0.055] rounded-2xl overflow-hidden grid grid-cols-1 lg:grid-cols-12">
        <div className="lg:col-span-7 lg:border-r border-white/[0.055]">
          <SecurityDoorStage
            hardwareStatus={hardwareStatus}
            authResult={authResult}
            isListening={isRecording}
            isAnalyzing={isProcessing}
          />
        </div>

        <div className="lg:col-span-5 border-t lg:border-t-0 border-white/[0.055]">
          <LiveIdentityCard
            policy={policy}
            authResult={authResult}
            authTimestamp={authTimestamp}
            dualSessionId={dualSessionId}
            dualRemainingSec={dualRemainingSec}
            cameraRef={videoRef}
            cameraStatus={cameraStatus}
            cameraError={cameraError}
            facePhaseLabel={facePhaseLabel}
            isRecording={isRecording}
            isProcessing={isProcessing}
            isLockoutActive={isLockout}
            lockoutRemainingSec={hardwareStatus?.lockout_remaining_seconds}
            failedAttempts={hardwareStatus?.failed_attempts}
            audioLevel={audioLevel}
            countdown={countdown}
            onStartFaceAuth={handleFaceAccessAttempt}
            onStartVoiceAuth={handleVoiceAccessAttempt}
            onResetSession={handleResetSession}
          />
        </div>
      </section>

      {/* TERTIARY: Compact Manual Hardware Control Strip */}
      <ManualDoorLockControl
        hardwareStatus={hardwareStatus}
        onStatusUpdated={() => loadDashboardData()}
      />

      {/* SUPPORTING: Minimal 4-Metric Horizontal Statistics Bar */}
      <section
        aria-label="System Statistics"
        className="bg-[#11151B] border border-white/[0.055] rounded-xl grid grid-cols-2 lg:grid-cols-4 divide-y lg:divide-y-0 lg:divide-x divide-white/[0.055]"
      >
        <div className="px-5 py-3.5 flex items-center justify-between">
          <div>
            <div className="text-xs text-[#929BA7]">Registered Identities</div>
            <div className="text-lg font-semibold text-[#F2F3F5] mt-0.5 tabular-nums">
              {stats?.total_users ?? 0}
            </div>
          </div>
          <span className="w-1.5 h-1.5 rounded-full bg-[#F59E0B]" />
        </div>

        <div className="px-5 py-3.5 flex items-center justify-between">
          <div>
            <div className="text-xs text-[#929BA7]">Successful Entries</div>
            <div className="text-lg font-semibold text-[#F2F3F5] mt-0.5 tabular-nums">
              {stats?.granted_attempts ?? 0}
            </div>
          </div>
          <span className="w-1.5 h-1.5 rounded-full bg-[#27C78B]" />
        </div>

        <div className="px-5 py-3.5 flex items-center justify-between">
          <div>
            <div className="text-xs text-[#929BA7]">Denied Attempts</div>
            <div className="text-lg font-semibold text-[#F2F3F5] mt-0.5 tabular-nums">
              {stats?.denied_attempts ?? 0}
            </div>
          </div>
          <span className="w-1.5 h-1.5 rounded-full bg-[#F04452]" />
        </div>

        <div className="px-5 py-3.5 flex items-center justify-between">
          <div>
            <div className="text-xs text-[#929BA7]">System Status</div>
            <div className="text-lg font-semibold text-[#F2F3F5] mt-0.5">
              {systemStatusText}
            </div>
          </div>
          <span className={`w-1.5 h-1.5 rounded-full ${systemDotColor}`} />
        </div>
      </section>

      {/* COLLAPSIBLE ADVANCED TECHNICAL DIAGNOSTICS */}
      <section className="bg-[#11151B] border border-white/[0.055] rounded-xl overflow-hidden">
        <button
          onClick={() => setShowAdvanced((v) => !v)}
          className="w-full px-5 py-3 flex items-center justify-between text-xs text-[#929BA7] hover:text-[#F2F3F5] transition-colors cursor-pointer"
        >
          <span className="font-mono uppercase tracking-wider">Advanced Technical Details</span>
          {showAdvanced ? (
            <ChevronDown className="w-4 h-4 text-[#F59E0B]" />
          ) : (
            <ChevronRight className="w-4 h-4 text-[#626D79]" />
          )}
        </button>

        {showAdvanced && (
          <div className="px-5 pb-5 pt-2 border-t border-white/[0.055] grid grid-cols-1 md:grid-cols-3 gap-4 text-xs font-mono">
            <div className="space-y-1.5">
              <div className="text-[#626D79] uppercase text-[10px]">Security Policy & Hardware</div>
              <div className="text-[#F2F3F5]">
                Mode: {policy?.auth_mode || 'VOICE_ONLY'} · Liveness:{' '}
                {policy?.liveness_required ? 'ON' : 'OFF'}
              </div>
              <div className="text-[#929BA7]">
                Angle: {doorState === 'UNLOCKED' ? '90°' : '10°'} · Port:{' '}
                {hardwareStatus?.com_port || 'Unavailable'}
              </div>
            </div>

            <div className="space-y-1.5">
              <div className="text-[#626D79] uppercase text-[10px]">Biometric Pipelines</div>
              <div className="text-[#F2F3F5]">Face: YuNet + SFace 128d + MediaPipe</div>
              <div className="text-[#929BA7]">
                Voice: Vosk ("{policy?.voice_challenge_phrase || 'OPEN THE DOOR'}") + ECAPA
              </div>
            </div>

            <div className="space-y-1.5">
              <div className="text-[#626D79] uppercase text-[10px]">Recent UART Stream</div>
              <div className="bg-[#090B0F] border border-white/[0.055] rounded-lg p-2 max-h-20 overflow-y-auto text-[11px] text-[#929BA7]">
                {uartSnippet.length === 0 ? (
                  <span className="text-[#626D79]">No recent UART lines captured.</span>
                ) : (
                  uartSnippet.map((line, idx) => <div key={idx}>{line}</div>)
                )}
              </div>
            </div>
          </div>
        )}
      </section>
    </div>
  );
};
