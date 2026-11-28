import React, { useEffect, useState, useRef } from 'react';
import { Lock, Unlock, ShieldAlert, Cpu } from 'lucide-react';
import { HardwareStatus, VerificationResult } from '../types';

interface SecurityDoorStageProps {
  hardwareStatus?: HardwareStatus | null;
  authResult?: VerificationResult | null;
  isListening?: boolean;
  isAnalyzing?: boolean;
}

type DoorVisualPhase =
  | 'LOCKED'
  | 'UNLOCKING'
  | 'OPENING'
  | 'OPEN'
  | 'CLOSING'
  | 'DENIED'
  | 'LOCKOUT'
  | 'DISCONNECTED';

export const SecurityDoorStage: React.FC<SecurityDoorStageProps> = ({
  hardwareStatus,
  authResult,
  isListening = false,
  isAnalyzing = false,
}) => {
  const isConnected = hardwareStatus?.connected ?? false;
  const isMock = hardwareStatus?.is_mock ?? true;
  const isLockout = hardwareStatus?.lockout_active ?? false;
  const rawDoorState = hardwareStatus?.door_state || 'LOCKED';
  const autoLockCountdown = hardwareStatus?.auto_lock_countdown;

  const isHardwareUnlocked = rawDoorState === 'UNLOCKED' || rawDoorState === 'OPENING';
  const isDeniedEvent =
    !isHardwareUnlocked &&
    (authResult?.decision === 'DENIED' || authResult?.decision === 'LOCKED_OUT');

  const [phase, setPhase] = useState<DoorVisualPhase>(
    !isConnected ? 'DISCONNECTED' : isHardwareUnlocked ? 'OPEN' : 'LOCKED'
  );
  const prevUnlockedRef = useRef<boolean>(isHardwareUnlocked);

  useEffect(() => {
    if (!isConnected) {
      setPhase('DISCONNECTED');
      prevUnlockedRef.current = isHardwareUnlocked;
      return;
    }
    if (isLockout) {
      setPhase('LOCKOUT');
      prevUnlockedRef.current = false;
      return;
    }

    const wasUnlocked = prevUnlockedRef.current;
    prevUnlockedRef.current = isHardwareUnlocked;

    if (isHardwareUnlocked && !wasUnlocked) {
      setPhase('UNLOCKING');
      const t1 = window.setTimeout(() => setPhase('OPENING'), 260);
      const t2 = window.setTimeout(() => setPhase('OPEN'), 900);
      return () => {
        clearTimeout(t1);
        clearTimeout(t2);
      };
    }

    if (!isHardwareUnlocked && wasUnlocked) {
      setPhase('CLOSING');
      const t = window.setTimeout(() => setPhase('LOCKED'), 650);
      return () => clearTimeout(t);
    }

    if (!isHardwareUnlocked) {
      setPhase(isDeniedEvent ? 'DENIED' : 'LOCKED');
    } else {
      setPhase('OPEN');
    }
  }, [isConnected, isLockout, isHardwareUnlocked, isDeniedEvent]);

  const doorOpen = phase === 'OPENING' || phase === 'OPEN';
  const boltRetracted = phase === 'UNLOCKING' || phase === 'OPENING' || phase === 'OPEN';
  const handleDepressed = phase === 'UNLOCKING' || phase === 'OPENING';

  // Restrained color logic: Amber primary/standby -> Green ONLY on authorized open -> Red ONLY on denial/lockout/fault
  const accent = (() => {
    if (!isConnected) {
      return {
        stateText: 'DISCONNECTED',
        lockText: 'Unavailable',
        led: '#626D79',
        ambient: 'rgba(98, 109, 121, 0.05)',
        badgeCls: 'text-[#929BA7] bg-[#171D25] border-white/[0.07]',
        icon: Cpu,
      };
    }
    if (phase === 'LOCKOUT') {
      return {
        stateText: 'LOCKOUT',
        lockText: 'Secured',
        led: '#F04452',
        ambient: 'rgba(240, 68, 82, 0.10)',
        badgeCls: 'text-[#F04452] bg-[#F04452]/10 border-[#F04452]/30',
        icon: ShieldAlert,
      };
    }
    if (phase === 'DENIED') {
      return {
        stateText: 'ACCESS DENIED',
        lockText: 'Bolt Engaged',
        led: '#F04452',
        ambient: 'rgba(240, 68, 82, 0.09)',
        badgeCls: 'text-[#F04452] bg-[#F04452]/10 border-[#F04452]/30',
        icon: ShieldAlert,
      };
    }
    if (phase === 'UNLOCKING') {
      return {
        stateText: 'UNLOCKING',
        lockText: 'Retracting Bolt',
        led: '#FF8A26',
        ambient: 'rgba(255, 138, 38, 0.10)',
        badgeCls: 'text-[#FF8A26] bg-[#F59E0B]/10 border-[#F59E0B]/30',
        icon: Unlock,
      };
    }
    if (phase === 'OPENING' || phase === 'OPEN') {
      return {
        stateText: isMock ? 'UNLOCKED (SIMULATED)' : 'UNLOCKED',
        lockText: 'Bolt Retracted',
        led: isMock ? '#F59E0B' : '#27C78B',
        ambient: isMock ? 'rgba(245, 158, 11, 0.09)' : 'rgba(39, 199, 139, 0.11)',
        badgeCls: isMock
          ? 'text-[#F59E0B] bg-[#F59E0B]/10 border-[#F59E0B]/30'
          : 'text-[#27C78B] bg-[#27C78B]/10 border-[#27C78B]/30',
        icon: Unlock,
      };
    }
    if (phase === 'CLOSING') {
      return {
        stateText: 'CLOSING',
        lockText: 'Engaging Bolt',
        led: '#F59E0B',
        ambient: 'rgba(245, 158, 11, 0.07)',
        badgeCls: 'text-[#F59E0B] bg-[#F59E0B]/10 border-[#F59E0B]/25',
        icon: Lock,
      };
    }
    return {
      stateText: 'LOCKED',
      lockText: 'Bolt Engaged',
      led: isListening || isAnalyzing ? '#FF8A26' : '#F59E0B',
      ambient: isListening || isAnalyzing ? 'rgba(255, 138, 38, 0.09)' : 'rgba(245, 158, 11, 0.06)',
      badgeCls: 'text-[#F59E0B] bg-[#F59E0B]/10 border-[#F59E0B]/25',
      icon: Lock,
    };
  })();

  const StateIcon = accent.icon;

  return (
    <div className="relative flex flex-col justify-between p-6 lg:p-8 min-h-[460px]">
      {/* Subtle state-driven top ambient spill */}
      <div
        className="absolute inset-0 pointer-events-none transition-all duration-700"
        style={{
          background: `radial-gradient(ellipse 65% 45% at 50% 0%, ${accent.ambient}, transparent 75%)`,
        }}
      />

      {/* Minimal Essential Door Telemetry Row (Single Source of Truth) */}
      <div className="relative z-10 flex flex-wrap items-center justify-between gap-3">
        <div
          className={`inline-flex items-center space-x-2 px-3 py-1 rounded-lg border text-xs font-mono font-medium tracking-wider ${accent.badgeCls}`}
        >
          <StateIcon className="w-3.5 h-3.5" />
          <span>{accent.stateText}</span>
        </div>

        <div className="flex items-center space-x-4 text-xs text-[#929BA7]">
          <span>
            <span className="text-[#626D79] mr-1.5">Lock:</span>
            <span className="text-[#F2F3F5] font-medium">{accent.lockText}</span>
          </span>
          <span className="w-px h-3 bg-white/[0.08]" />
          <span className="font-mono">
            {doorOpen ? '74° Open' : '0° Closed'}
          </span>
          <span className="hidden sm:inline-block w-px h-3 bg-white/[0.08]" />
          <span className="hidden sm:inline-block text-[11px] font-mono text-[#626D79]">
            {!isConnected ? 'No Hardware' : isMock ? 'Simulated' : 'Physical'}
          </span>
        </div>
      </div>

      {/* Interactive 3D Brushed Graphite Security Door Centerpiece */}
      <div className="relative z-10 flex-1 flex items-center justify-center py-6">
        {/* Floor Depth Shadow */}
        <div
          className="absolute bottom-3 left-1/2 -translate-x-1/2 w-72 h-5 rounded-full blur-xl pointer-events-none transition-all duration-700"
          style={{
            backgroundColor: doorOpen
              ? isMock
                ? 'rgba(245, 158, 11, 0.16)'
                : 'rgba(39, 199, 139, 0.18)'
              : 'rgba(0, 0, 0, 0.72)',
          }}
        />

        {/* Machined Steel Door Frame */}
        <div className="relative w-[256px] sm:w-[280px] h-[368px] sm:h-[396px] p-3 rounded-t-xl bg-gradient-to-b from-[#1C232D] via-[#131820] to-[#0D1016] border border-white/[0.10] shadow-[0_24px_60px_rgba(0,0,0,0.8)]">
          {/* Restrained Architectural Top Amber/State Accent Strip */}
          <div
            className="absolute top-1.5 left-3 right-3 h-[2px] rounded-full transition-colors duration-500"
            style={{
              backgroundColor: accent.led,
              boxShadow: `0 0 10px ${accent.led}66`,
            }}
          />

          {/* 3D Perspective Aperture */}
          <div
            className="relative w-full h-full rounded-t-md overflow-hidden bg-[#06080B] border border-black/80"
            style={{ perspective: '1600px' }}
          >
            {/* Interior Threshold Depth (revealed on door swing) */}
            <div className="absolute inset-0 vault-interior flex flex-col items-center justify-between p-5">
              <div className="w-20 h-1 rounded-full bg-white/20 blur-[1px]" />
              <div className="text-center space-y-1.5 my-auto">
                <div className="text-[10px] font-mono tracking-[0.22em] text-[#626D79] uppercase">
                  ACCESS ZONE 01
                </div>
                <div
                  className={`text-xs font-medium ${
                    isMock ? 'text-[#F59E0B]' : 'text-[#27C78B]'
                  }`}
                >
                  {isMock ? 'Simulated Open' : 'Clearance Granted'}
                </div>
              </div>
              <div className="w-full h-12 border-t border-white/[0.06]" />
            </div>

            {/* Right Jamb Motorized Deadbolt Strike */}
            <div className="absolute right-0 top-[46%] -translate-y-1/2 w-4 h-20 bg-[#11151B] border-l border-white/[0.08] flex flex-col justify-center items-end z-10 pr-0.5 space-y-2.5">
              <div
                className={`h-3.5 rounded-l-sm transition-all duration-300 ease-out border border-white/15 ${
                  boltRetracted
                    ? 'w-1 bg-[#27C78B]/70 opacity-35'
                    : 'w-3.5 bg-gradient-to-l from-[#8D96A3] to-[#CBD5E1]'
                }`}
              />
              <div
                className={`h-2.5 rounded-l-sm transition-all duration-300 ease-out border border-white/10 ${
                  boltRetracted
                    ? 'w-1 bg-[#27C78B]/50 opacity-35'
                    : 'w-2.5 bg-gradient-to-l from-[#5E6773] to-[#94A3B8]'
                }`}
              />
            </div>

            {/* Swinging Brushed Graphite Steel Door Leaf */}
            <div
              className="absolute inset-0 origin-left transition-transform duration-700"
              style={{
                transform: `rotateY(${doorOpen ? -74 : 0}deg)`,
                transformStyle: 'preserve-3d',
                transitionTimingFunction: 'cubic-bezier(0.22, 1, 0.36, 1)',
              }}
            >
              <div
                className="absolute inset-0 brushed-graphite border border-white/[0.12] rounded-t-sm flex flex-col justify-between p-4 shadow-[inset_0_1px_0_rgba(255,255,255,0.10)]"
                style={{ backfaceVisibility: 'hidden' }}
              >
                {/* 3 Precision Steel Hinges */}
                {[16, 49, 82].map((topPct) => (
                  <div
                    key={topPct}
                    style={{ top: `${topPct}%` }}
                    className="absolute -left-[3px] w-2 h-8 bg-gradient-to-r from-[#47505C] via-[#94A3B8] to-[#2F3640] rounded-r-sm border-y border-r border-white/15"
                  />
                ))}

                {/* Integrated Upper Architectural Reveal & Optical Bar */}
                <div className="h-16 rounded border border-white/[0.05] bg-black/20 p-3 flex items-center justify-between">
                  <div
                    className="w-10 h-[2px] rounded-full transition-colors duration-300"
                    style={{ backgroundColor: accent.led }}
                  />
                  <div className="w-1.5 h-1.5 rounded-full bg-white/15" />
                </div>

                {/* Middle Hardware: Recessed Biometric Sensor + Titanium Lever Handle */}
                <div className="relative flex items-center justify-end my-auto space-x-2.5">
                  {/* Embedded Biometric Scanner Module */}
                  <div className="w-11 h-18 rounded-md bg-[#090B0F] border border-white/[0.12] p-1.5 flex flex-col items-center justify-between relative overflow-hidden">
                    <div className="w-6 h-6 rounded-full border border-white/10 bg-[#11151B] flex items-center justify-center relative overflow-hidden mt-1">
                      <div
                        className="w-2.5 h-2.5 rounded-full transition-colors duration-300"
                        style={{ backgroundColor: accent.led }}
                      />
                      {(isListening || isAnalyzing) && (
                        <div className="absolute inset-x-0 top-0 h-[1px] bg-[#F59E0B] animate-scan-sweep" />
                      )}
                    </div>
                    <div
                      className="w-5 h-[2px] rounded-full mb-1 transition-colors duration-300"
                      style={{ backgroundColor: accent.led }}
                    />
                  </div>

                  {/* Machined Titanium Lock Escutcheon & Architectural Handle */}
                  <div className="w-7 h-26 rounded bg-gradient-to-b from-[#2A313C] via-[#1C222B] to-[#13171E] border border-white/[0.14] shadow-md flex flex-col items-center justify-between py-2.5">
                    <div
                      className="w-3.5 h-[2px] rounded-full transition-colors duration-300"
                      style={{ backgroundColor: accent.led }}
                    />
                    <div className="relative w-4 h-4 rounded-full bg-gradient-to-br from-[#646E7A] to-[#1F252E] border border-white/20 flex items-center justify-center">
                      <div
                        className="absolute right-1.5 w-11 h-2 rounded-l-full bg-gradient-to-b from-[#CBD5E1] via-[#94A3B8] to-[#475569] border border-white/25 shadow origin-right transition-transform duration-300"
                        style={{
                          transform: `rotate(${handleDepressed ? -14 : 0}deg)`,
                        }}
                      />
                    </div>
                    <div className="w-2 h-2 rounded-full bg-[#090B0F] border border-white/15" />
                  </div>
                </div>

                {/* Lower Architectural Kick Plate */}
                <div className="h-14 rounded border border-white/[0.045] bg-black/25" />
              </div>

              {/* 3D Solid Door Edge Thickness */}
              <div
                className="absolute top-0 right-0 w-3.5 h-full bg-gradient-to-r from-[#232A34] to-[#11151B] border-y border-white/[0.08]"
                style={{
                  transform: 'rotateY(90deg)',
                  transformOrigin: 'right center',
                }}
              />
            </div>
          </div>
        </div>
      </div>

      {/* Bottom Auto-Relock or Lockout Bar (Only when active) */}
      {(isHardwareUnlocked && typeof autoLockCountdown === 'number' && autoLockCountdown > 0) ||
      isLockout ? (
        <div className="relative z-10 pt-2">
          {isLockout ? (
            <div className="flex items-center justify-between text-xs font-mono text-[#F04452]">
              <span>LOCKOUT ACTIVE</span>
              <span>{hardwareStatus?.lockout_remaining_seconds?.toFixed(0)}s remaining</span>
            </div>
          ) : (
            <div className="space-y-1.5">
              <div className="flex justify-between text-[11px] font-mono text-[#929BA7]">
                <span>Auto-relock</span>
                <span className={isMock ? 'text-[#F59E0B]' : 'text-[#27C78B]'}>
                  {autoLockCountdown?.toFixed(1)}s
                </span>
              </div>
              <div className="w-full h-1 bg-[#090B0F] rounded-full overflow-hidden">
                <div
                  className={`h-full transition-all duration-200 ease-linear rounded-full ${
                    isMock ? 'bg-[#F59E0B]' : 'bg-[#27C78B]'
                  }`}
                  style={{ width: `${Math.min(100, ((autoLockCountdown || 0) / 5.0) * 100)}%` }}
                />
              </div>
            </div>
          )}
        </div>
      ) : (
        <div className="h-4" />
      )}
    </div>
  );
};
