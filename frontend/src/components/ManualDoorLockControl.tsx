import React, { useState, useEffect, useCallback } from 'react';
import { Lock, Unlock, RefreshCw, Loader2, AlertTriangle } from 'lucide-react';
import { HardwareStatus } from '../types';
import { getHardwareStatus, sendHardwareCommand } from '../services/api';

interface ManualDoorLockControlProps {
  hardwareStatus?: HardwareStatus | null;
  onStatusUpdated?: (status: HardwareStatus) => void;
}

export const ManualDoorLockControl: React.FC<ManualDoorLockControlProps> = ({
  hardwareStatus: propHardwareStatus,
  onStatusUpdated,
}) => {
  const [localStatus, setLocalStatus] = useState<HardwareStatus | null>(propHardwareStatus || null);
  const [isProcessing, setIsProcessing] = useState<boolean>(false);
  const [activeCommand, setActiveCommand] = useState<'UNLOCK' | 'LOCK' | 'STATUS' | null>(null);
  const [feedback, setFeedback] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

  useEffect(() => {
    if (propHardwareStatus) {
      setLocalStatus(propHardwareStatus);
    }
  }, [propHardwareStatus]);

  const refreshState = useCallback(
    async (manual: boolean = false) => {
      try {
        if (manual) {
          setIsProcessing(true);
          setActiveCommand('STATUS');
        }
        const data = await getHardwareStatus();
        setLocalStatus(data);
        if (onStatusUpdated) onStatusUpdated(data);
        if (manual) {
          setFeedback(
            data.connected
              ? { type: 'ok', text: `Hardware status synced (${data.door_state}).` }
              : { type: 'err', text: 'Hardware disconnected.' }
          );
        }
      } catch (err: any) {
        if (manual) {
          setFeedback({ type: 'err', text: err.message || 'Status query failed.' });
        }
      } finally {
        if (manual) {
          setIsProcessing(false);
          setActiveCommand(null);
        }
      }
    },
    [onStatusUpdated]
  );

  useEffect(() => {
    refreshState(false);
  }, [refreshState]);

  const handleCommand = async (cmd: 'UNLOCK' | 'LOCK') => {
    if (isProcessing) return;
    if (!localStatus?.connected) {
      setFeedback({ type: 'err', text: 'Cannot execute: ESP32 hardware is disconnected.' });
      return;
    }

    setIsProcessing(true);
    setActiveCommand(cmd);
    setFeedback(null);

    try {
      const res = await sendHardwareCommand(cmd);
      if (res.success) {
        const nextDoorState =
          (res.door_state as HardwareStatus['door_state']) ||
          (cmd === 'UNLOCK' ? 'UNLOCKED' : 'LOCKED');

        setLocalStatus((prev) => (prev ? { ...prev, door_state: nextDoorState } : null));
        setFeedback({
          type: 'ok',
          text: localStatus?.is_mock
            ? `Simulated ${cmd} confirmed (${nextDoorState}).`
            : `Hardware ${cmd} executed (${nextDoorState}).`,
        });

        window.setTimeout(() => refreshState(false), 400);
      } else {
        throw new Error(res.message || 'Hardware command failed.');
      }
    } catch (err: any) {
      setFeedback({ type: 'err', text: `${cmd} failed: ${err.message}` });
    } finally {
      setIsProcessing(false);
      setActiveCommand(null);
    }
  };

  const isConnected = localStatus?.connected ?? false;
  const isMock = localStatus?.is_mock ?? false;
  const isUnlocked = localStatus?.door_state === 'UNLOCKED';

  return (
    <section
      aria-label="Hardware Control Strip"
      className="bg-[#11151B] border border-white/[0.055] rounded-xl px-5 py-3.5 space-y-2.5"
    >
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
        {/* Left: Compact Status Readout */}
        <div className="flex flex-wrap items-center gap-3">
          <div className="flex items-center space-x-2 text-xs font-mono font-semibold text-[#F2F3F5] uppercase tracking-wider">
            {isUnlocked ? (
              <Unlock className={`w-4 h-4 ${isMock ? 'text-[#F59E0B]' : 'text-[#27C78B]'}`} />
            ) : (
              <Lock className="w-4 h-4 text-[#F59E0B]" />
            )}
            <span>Hardware Control</span>
          </div>

          <span className="hidden sm:inline-block w-px h-3.5 bg-white/[0.08]" />

          <div className="flex flex-wrap items-center gap-2 text-xs text-[#929BA7]">
            <span className="font-mono text-[#F2F3F5]">
              {!isConnected ? 'OFFLINE' : isUnlocked ? 'UNLOCKED' : 'LOCKED'}
            </span>
            <span>·</span>
            <span>
              Relay:{' '}
              {!isConnected
                ? 'Unavailable'
                : isMock
                ? isUnlocked
                  ? 'Sim Active'
                  : 'Sim Standby'
                : isUnlocked
                ? 'Energized'
                : 'De-energized'}
            </span>
            {isConnected && isMock && (
              <span className="px-2 py-0.5 rounded text-[10px] font-mono bg-[#F59E0B]/10 border border-[#F59E0B]/30 text-[#F59E0B]">
                SIMULATED
              </span>
            )}
          </div>
        </div>

        {/* Right: Clear Industrial Actions */}
        <div className="flex items-center space-x-2.5 shrink-0">
          <button
            onClick={() => handleCommand('UNLOCK')}
            disabled={!isConnected || isProcessing || isUnlocked}
            className={`px-4 py-2 rounded-lg text-xs font-mono font-bold tracking-wider uppercase inline-flex items-center space-x-2 transition-colors cursor-pointer ${
              !isConnected || isUnlocked
                ? 'bg-[#171D25] text-[#626D79] border border-white/[0.05] cursor-not-allowed'
                : 'bg-[#F59E0B] hover:bg-[#FF8A26] text-[#090B0F]'
            }`}
          >
            {isProcessing && activeCommand === 'UNLOCK' ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Unlock className="w-3.5 h-3.5" />
            )}
            <span>UNLOCK</span>
          </button>

          <button
            onClick={() => handleCommand('LOCK')}
            disabled={!isConnected || isProcessing || !isUnlocked}
            className={`px-4 py-2 rounded-lg text-xs font-mono font-bold tracking-wider uppercase inline-flex items-center space-x-2 border transition-colors cursor-pointer ${
              !isConnected || !isUnlocked
                ? 'bg-[#171D25] text-[#626D79] border-white/[0.05] cursor-not-allowed'
                : 'bg-[#1C232D] hover:bg-[#232C38] text-[#F2F3F5] border-white/[0.12]'
            }`}
          >
            {isProcessing && activeCommand === 'LOCK' ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Lock className="w-3.5 h-3.5" />
            )}
            <span>LOCK</span>
          </button>

          <button
            onClick={() => refreshState(true)}
            disabled={isProcessing}
            title="Sync lock status"
            className="p-2 rounded-lg bg-[#171D25] hover:bg-[#1C232D] border border-white/[0.055] text-[#929BA7] hover:text-white cursor-pointer disabled:opacity-40"
          >
            <RefreshCw
              className={`w-3.5 h-3.5 ${activeCommand === 'STATUS' ? 'animate-spin text-[#F59E0B]' : ''}`}
            />
          </button>
        </div>
      </div>

      {/* Inline Connection Error or Concise Feedback */}
      {!isConnected ? (
        <div className="flex items-center space-x-2 text-xs text-[#F04452]">
          <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
          <span>Hardware disconnected — manual physical actuation is unavailable.</span>
        </div>
      ) : feedback ? (
        <div
          className={`text-xs font-mono ${
            feedback.type === 'ok' ? 'text-[#929BA7]' : 'text-[#F04452]'
          }`}
        >
          {feedback.text}
        </div>
      ) : null}
    </section>
  );
};
