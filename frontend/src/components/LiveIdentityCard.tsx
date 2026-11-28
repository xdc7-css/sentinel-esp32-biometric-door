import React, { useState, useEffect } from 'react';
import {
  Camera,
  CheckCircle2,
  Loader2,
  Mic,
  ScanFace,
  ShieldCheck,
  UserCheck,
  UserX,
  VideoOff,
  XCircle,
} from 'lucide-react';
import { AuthMode, PublicPolicy, VerificationResult } from '../types';
import { VoiceWaveformVisualizer } from './VoiceWaveformVisualizer';
import { CameraStatus } from '../hooks/useCamera';

interface LiveIdentityCardProps {
  policy: PublicPolicy | null;
  authResult: VerificationResult | null;
  authTimestamp?: string | null;
  dualSessionId: string | null;
  dualRemainingSec: number;
  cameraRef: (node: HTMLVideoElement | null) => void;
  cameraStatus: CameraStatus;
  cameraError: string | null;
  facePhaseLabel: string;
  isRecording: boolean;
  isProcessing: boolean;
  isLockoutActive?: boolean;
  lockoutRemainingSec?: number;
  failedAttempts?: number;
  audioLevel: number;
  countdown: number;
  onStartFaceAuth: () => void;
  onStartVoiceAuth: () => void;
  onResetSession: () => void;
}

export const LiveIdentityCard: React.FC<LiveIdentityCardProps> = ({
  policy,
  authResult,
  authTimestamp,
  dualSessionId,
  dualRemainingSec,
  cameraRef,
  cameraStatus,
  cameraError,
  facePhaseLabel,
  isRecording,
  isProcessing,
  isLockoutActive = false,
  lockoutRemainingSec = 0,
  failedAttempts = 0,
  audioLevel,
  countdown,
  onStartFaceAuth,
  onStartVoiceAuth,
  onResetSession,
}) => {
  const [imgError, setImgError] = useState<boolean>(false);

  useEffect(() => {
    setImgError(false);
  }, [authResult?.photo_url, authResult?.decision]);

  const authMode: AuthMode = (policy?.auth_mode as AuthMode) || 'VOICE_ONLY';
  const challengePhrase = policy?.voice_challenge_phrase || 'OPEN THE DOOR';

  const isVoiceStepVerified =
    authMode === 'DUAL' &&
    Boolean(dualSessionId) &&
    (authResult?.decision === 'VOICE_STEP_VERIFIED' ||
      authResult?.next_step === 'FACE_REQUIRED' ||
      Boolean(dualSessionId && authResult?.decision === 'DENIED'));

  // Camera viewport should be shown in FACE_ONLY, or in DUAL once Step 1 (Voice) has passed
  const showCameraFeed =
    authMode === 'FACE_ONLY' || (authMode === 'DUAL' && isVoiceStepVerified);

  const state:
    | 'LISTENING'
    | 'PROCESSING'
    | 'VOICE_STEP_OK'
    | 'AUTHORIZED'
    | 'DENIED'
    | 'LOCKOUT'
    | 'IDLE' = (() => {
    if (isRecording) return 'LISTENING';
    if (isProcessing) return 'PROCESSING';
    if (isLockoutActive || authResult?.decision === 'LOCKED_OUT') return 'LOCKOUT';
    if (authResult?.decision === 'GRANTED') return 'AUTHORIZED';
    if (authMode === 'DUAL' && isVoiceStepVerified && authResult?.decision === 'VOICE_STEP_VERIFIED') {
      return 'VOICE_STEP_OK';
    }
    if (authResult?.decision === 'DENIED') return 'DENIED';
    return 'IDLE';
  })();

  const modeBadgeLabel =
    authMode === 'DUAL'
      ? 'DUAL (VOICE → FACE)'
      : authMode === 'FACE_ONLY'
        ? 'FACE RECOGNITION'
        : 'VOICE RECOGNITION';

  const shouldUseFaceAction =
    authMode === 'FACE_ONLY' || (authMode === 'DUAL' && isVoiceStepVerified);

  return (
    <div className="flex flex-col justify-between p-6 lg:p-8 min-h-[480px]">
      {/* State & Policy Header */}
      <div className="flex items-center justify-between gap-2 pb-4 border-b border-white/[0.055]">
        <div className="flex items-center space-x-2">
          <h2 className="text-xs font-mono uppercase tracking-[0.14em] text-[#929BA7]">
            {state === 'LISTENING'
              ? 'LISTENING FOR PHRASE'
              : state === 'PROCESSING'
              ? facePhaseLabel || 'VERIFYING IDENTITY'
              : state === 'VOICE_STEP_OK'
              ? 'STEP 1 COMPLETE · FACE NEXT'
              : state === 'AUTHORIZED'
              ? 'ACCESS GRANTED'
              : state === 'DENIED'
              ? 'ACCESS DENIED'
              : state === 'LOCKOUT'
              ? 'SECURITY LOCKOUT'
              : 'READY FOR AUTHENTICATION'}
          </h2>
        </div>

        <div className="flex items-center space-x-2">
          {isVoiceStepVerified && dualRemainingSec > 0 && (
            <span className="text-[11px] font-mono text-[#FFB84D]">
              {Math.ceil(dualRemainingSec)}s
            </span>
          )}
          <span className="px-2 py-0.5 rounded bg-[#171D25] border border-white/[0.07] text-[10px] font-mono text-[#F59E0B]">
            {modeBadgeLabel}
          </span>
        </div>
      </div>

      {/* Main Dynamic Body */}
      <div className="flex-1 flex flex-col justify-center py-5 space-y-5">
        {/* Persistent Webcam Element while camera feed is eligible (hidden cleanly when AUTHORIZED) */}
        {showCameraFeed && (
          <div
            className={
              state === 'AUTHORIZED'
                ? 'hidden'
                : 'relative rounded-xl overflow-hidden bg-[#090B0F] border border-white/[0.07] aspect-[16/9]'
            }
          >
            <video
              ref={cameraRef}
              autoPlay
              playsInline
              muted
              className={`w-full h-full object-cover ${cameraStatus === 'ready' ? 'opacity-100' : 'opacity-0'
                }`}
            />

            {cameraStatus === 'ready' && (
              <div className="pointer-events-none absolute inset-4 border border-[#F59E0B]/25 rounded-lg flex items-start justify-between p-2">
                <span className="px-1.5 py-0.5 rounded bg-[#090B0F]/80 text-[10px] font-mono text-[#27C78B]">
                  {isProcessing ? facePhaseLabel || 'ANALYZING' : 'CAMERA READY'}
                </span>
                {policy?.liveness_required && (
                  <span className="px-1.5 py-0.5 rounded bg-[#090B0F]/80 text-[10px] font-mono text-[#FFB84D]">
                    LIVENESS ON
                  </span>
                )}
              </div>
            )}

            {cameraStatus !== 'ready' && (
              <div className="absolute inset-0 flex flex-col items-center justify-center p-4 text-center space-y-2">
                {cameraStatus === 'initializing' ? (
                  <>
                    <Loader2 className="w-6 h-6 text-[#F59E0B] animate-spin" />
                    <span className="text-xs font-mono text-[#929BA7]">CAMERA INITIALIZING...</span>
                  </>
                ) : (
                  <>
                    <VideoOff className="w-6 h-6 text-[#626D79]" />
                    <span className="text-xs text-[#929BA7]">
                      {cameraError || 'Camera initializes for facial scan'}
                    </span>
                  </>
                )}
              </div>
            )}
          </div>
        )}

        {/* DUAL Progressive Checklist: 1. Voice -> 2. Face */}
        {authMode === 'DUAL' && state !== 'AUTHORIZED' && (
          <div className="grid grid-cols-2 gap-2 text-xs font-mono">
            <div
              className={`px-3 py-2 rounded-lg border flex items-center space-x-2 ${
                isVoiceStepVerified
                  ? 'bg-[#27C78B]/10 border-[#27C78B]/35 text-[#27C78B]'
                  : 'bg-[#F59E0B]/10 border-[#F59E0B]/40 text-[#FFB84D]'
              }`}
            >
              <Mic className="w-3.5 h-3.5 shrink-0" />
              <span>1. Voice Match</span>
            </div>
            <div
              className={`px-3 py-2 rounded-lg border flex items-center space-x-2 ${
                isVoiceStepVerified
                  ? 'bg-[#F59E0B]/10 border-[#F59E0B]/40 text-[#FFB84D]'
                  : 'bg-[#090B0F] border-white/[0.04] text-[#626D79]'
              }`}
            >
              <ScanFace className="w-3.5 h-3.5 shrink-0" />
              <span>2. Face + Liveness</span>
            </div>
          </div>
        )}

        {/* IDLE */}
        {state === 'IDLE' && (
          <div className="text-center space-y-3">
            {(authMode === 'VOICE_ONLY' || (authMode === 'DUAL' && !isVoiceStepVerified)) && (
              <>
                <div className="w-14 h-14 mx-auto rounded-2xl bg-[#171D25] border border-[#F59E0B]/25 flex items-center justify-center text-[#F59E0B]">
                  <Mic className="w-6 h-6" />
                </div>
                <VoiceWaveformVisualizer isListening={false} isProcessing={false} audioLevel={0} />
              </>
            )}

            <div className="space-y-1">
              <div className="text-base font-semibold text-[#F2F3F5]">
                {authMode === 'FACE_ONLY'
                  ? 'Facial Recognition Ready'
                  : authMode === 'DUAL'
                  ? 'Step 1 · Speak Challenge Phrase'
                  : 'Voice Verification Ready'}
              </div>
              <p className="text-xs text-[#929BA7]">
                {authMode === 'FACE_ONLY'
                  ? 'Captures multi-frame video for live face matching and anti-spoofing.'
                  : authMode === 'DUAL'
                  ? `Speak "${challengePhrase}" first, then verify your face on camera.`
                  : `Speak "${challengePhrase}" clearly to authenticate.`}
              </p>
            </div>
          </div>
        )}

        {/* VOICE STEP VERIFIED (DUAL STEP 2 PROMPT) */}
        {state === 'VOICE_STEP_OK' && authResult && (
          <div className="bg-[#090B0F] border border-[#F59E0B]/35 rounded-xl p-4 space-y-2.5">
            <div className="flex items-center justify-between">
              <div className="flex items-center space-x-2 text-xs text-[#27C78B] font-medium">
                <ShieldCheck className="w-4 h-4" />
                <span>Voice Verified: {authResult.speaker_name}</span>
              </div>
              <button
                onClick={onResetSession}
                className="text-[11px] font-mono text-[#929BA7] hover:text-white cursor-pointer"
              >
                Reset
              </button>
            </div>
            <p className="text-xs text-[#929BA7]">
              Step 2 ready: look naturally at the camera and start facial verification to confirm
              identity binding. Door remains locked until face + liveness passes.
            </p>
          </div>
        )}

        {/* LISTENING */}
        {state === 'LISTENING' && (
          <div className="space-y-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center space-x-3">
                <div className="w-9 h-9 rounded-xl bg-[#F59E0B]/15 border border-[#F59E0B]/35 flex items-center justify-center text-[#FF8A26]">
                  <Mic className="w-4 h-4 animate-pulse" />
                </div>
                <div>
                  <div className="text-sm font-semibold text-[#F2F3F5]">Listening</div>
                  <div className="text-xs font-mono text-[#929BA7]">
                    Speak "{challengePhrase}" • {countdown.toFixed(1)}s
                  </div>
                </div>
              </div>
              <span className="text-xs font-mono text-[#F59E0B]">
                {(audioLevel * 100).toFixed(0)}%
              </span>
            </div>

            <VoiceWaveformVisualizer isListening={true} isProcessing={false} audioLevel={audioLevel} />
          </div>
        )}

        {/* PROCESSING */}
        {state === 'PROCESSING' && (
          <div className="space-y-4 text-center py-2">
            <Loader2 className="w-8 h-8 text-[#F59E0B] animate-spin mx-auto" />
            <div className="space-y-1">
              <div className="text-sm font-semibold text-[#F2F3F5]">
                {facePhaseLabel || 'Verifying Biometrics'}
              </div>
              <div className="text-xs text-[#929BA7]">
                Running server-enforced biometric & anti-spoof validation
              </div>
            </div>
          </div>
        )}

        {/* AUTHORIZED (Photo + Name + Honest Hardware Actuation Telemetry) */}
        {state === 'AUTHORIZED' && authResult && (
          <div className="space-y-4">
            <div className="flex items-center space-x-4">
              <div className="relative w-24 h-28 rounded-xl overflow-hidden border border-[#27C78B]/50 bg-[#090B0F] shrink-0">
                {authResult.photo_url && !imgError ? (
                  <img
                    src={authResult.photo_url}
                    alt={authResult.speaker_name}
                    className="w-full h-full object-cover"
                    onError={() => setImgError(true)}
                  />
                ) : (
                  <div className="w-full h-full flex items-center justify-center text-[#27C78B]">
                    <UserCheck className="w-7 h-7" />
                  </div>
                )}
              </div>

              <div className="min-w-0 flex-1 space-y-1.5">
                <div className="inline-flex items-center space-x-1.5 text-xs font-medium text-[#27C78B]">
                  <CheckCircle2 className="w-4 h-4" />
                  <span>Access Granted</span>
                </div>
                <div className="text-xl font-bold text-[#F2F3F5] truncate">
                  {authResult.speaker_name}
                </div>
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs font-mono text-[#929BA7]">
                  {typeof authResult.similarity_score === 'number' &&
                    authResult.similarity_score > 0 && (
                      <span className="text-[#27C78B]">
                        Score {(authResult.similarity_score * 100).toFixed(1)}%
                      </span>
                    )}
                  <span>{authTimestamp || new Date().toLocaleTimeString()}</span>
                </div>
              </div>
            </div>

            {/* Honest Hardware Actuation Readout */}
            <div className="grid grid-cols-2 gap-2 pt-3 border-t border-white/[0.055] text-[11px] font-mono">
              <div className="text-[#929BA7]">
                Auth: <span className="text-[#27C78B]">{authResult.auth_mode || authMode}</span>
              </div>
              <div className="text-[#929BA7]">
                Cmd Sent:{' '}
                <span className={authResult.command_sent ? 'text-[#27C78B]' : 'text-[#F04452]'}>
                  {authResult.command_sent ? 'YES' : 'NO'}
                </span>
              </div>
              <div className="text-[#929BA7]">
                Hardware ACK:{' '}
                <span
                  className={
                    authResult.hardware_acknowledged ? 'text-[#27C78B]' : 'text-[#F04452]'
                  }
                >
                  {authResult.hardware_ack || 'UNKNOWN'}
                </span>
              </div>
              <div className="text-[#929BA7]">
                Door:{' '}
                <span className="text-[#F2F3F5]">
                  {authResult.door_state}
                  {authResult.is_simulated ? ' (SIM)' : ''}
                </span>
              </div>
            </div>

            <div className="text-xs text-[#929BA7]">{authResult.message}</div>
          </div>
        )}

        {/* DENIED / LOCKOUT (Zero unauthorized photos ever displayed) */}
        {(state === 'DENIED' || state === 'LOCKOUT') && (
          <div className="space-y-3">
            <div className="flex items-center space-x-4">
              <div className="w-16 h-20 rounded-xl bg-[#090B0F] border border-[#F04452]/35 flex flex-col items-center justify-center text-[#F04452] shrink-0">
                <UserX className="w-6 h-6 mb-1" />
                <span className="text-[10px] font-mono font-semibold">
                  {state === 'LOCKOUT' ? 'LOCKED' : 'DENIED'}
                </span>
              </div>

              <div className="space-y-1 min-w-0 flex-1">
                <div className="inline-flex items-center space-x-1.5 text-xs font-medium text-[#F04452]">
                  <XCircle className="w-4 h-4" />
                  <span>
                    {state === 'LOCKOUT'
                      ? 'Security Lockout'
                      : authResult?.reason_code || 'Access Denied'}
                  </span>
                </div>
                <div className="text-sm font-semibold text-[#F2F3F5]">
                  {state === 'LOCKOUT'
                    ? `Try again in ${Math.ceil(lockoutRemainingSec || authResult?.lockout_remaining_seconds || 0)}s`
                    : 'Verification Rejected'}
                </div>
                <div className="text-xs text-[#929BA7] break-words">
                  {authResult?.message || 'Authentication rejected.'}
                </div>
                {failedAttempts > 0 && (
                  <div className="text-[11px] font-mono text-[#F04452]">
                    Failed attempts: {failedAttempts}
                  </div>
                )}
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Primary Action Button (Enforces Server Policy Mode: Voice -> Face in DUAL) */}
      <div className="pt-4 border-t border-white/[0.055] flex items-center gap-2">
        {shouldUseFaceAction ? (
          <button
            onClick={onStartFaceAuth}
            disabled={isRecording || isProcessing || isLockoutActive}
            className={`w-full py-3 px-5 rounded-xl text-xs font-semibold tracking-wider uppercase flex items-center justify-center space-x-2.5 transition-colors duration-150 cursor-pointer ${isProcessing
              ? 'bg-[#171D25] border border-white/[0.08] text-[#F59E0B]'
              : isLockoutActive
                ? 'bg-[#171D25] border border-white/[0.055] text-[#626D79] cursor-not-allowed'
                : 'bg-[#F59E0B] hover:bg-[#FF8A26] active:scale-[0.99] text-[#090B0F] font-bold'
              } disabled:cursor-not-allowed`}
          >
            <Camera className="w-4 h-4" />
            <span>
              {isProcessing
                ? facePhaseLabel || 'ANALYZING FACE...'
                : isLockoutActive
                ? `LOCKOUT (${Math.ceil(lockoutRemainingSec)}s)`
                : authMode === 'DUAL'
                ? 'STEP 2: VERIFY FACE & LIVENESS'
                : 'START FACE AUTHENTICATION'}
            </span>
          </button>
        ) : (
          <button
            onClick={onStartVoiceAuth}
            disabled={isRecording || isProcessing || isLockoutActive}
            className={`w-full py-3 px-5 rounded-xl text-xs font-semibold tracking-wider uppercase flex items-center justify-center space-x-2.5 transition-colors duration-150 cursor-pointer ${isRecording
              ? 'bg-[#FF8A26]/20 border border-[#FF8A26]/45 text-[#FFB84D]'
              : isProcessing
                ? 'bg-[#171D25] border border-white/[0.08] text-[#F59E0B]'
                : isLockoutActive
                  ? 'bg-[#171D25] border border-white/[0.055] text-[#626D79] cursor-not-allowed'
                  : 'bg-[#F59E0B] hover:bg-[#FF8A26] active:scale-[0.99] text-[#090B0F] font-bold'
              } disabled:cursor-not-allowed`}
          >
            <Mic className={`w-4 h-4 ${isRecording ? 'animate-pulse' : ''}`} />
            <span>
              {isRecording
                ? 'RECORDING PHRASE...'
                : isProcessing
                ? 'VERIFYING VOICE...'
                : isLockoutActive
                ? `LOCKOUT (${Math.ceil(lockoutRemainingSec)}s)`
                : authMode === 'DUAL'
                ? 'STEP 1: SPEAK CHALLENGE PHRASE'
                : 'START VOICE AUTHENTICATION'}
            </span>
          </button>
        )}

        {isVoiceStepVerified && (
          <button
            onClick={onResetSession}
            disabled={isProcessing}
            className="py-3 px-3.5 rounded-xl text-xs font-mono bg-[#171D25] hover:bg-[#1C232D] border border-white/[0.07] text-[#929BA7] hover:text-white cursor-pointer shrink-0"
            title="Cancel and restart Step 1"
          >
            Reset
          </button>
        )}
      </div>
    </div>
  );
};
