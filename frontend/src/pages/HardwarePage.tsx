import React, { useState, useEffect, useRef } from 'react';
import {
  Cpu,
  Terminal,
  Lock,
  Unlock,
  Mic,
  Zap,
  ArrowRight,
  Radio,
} from 'lucide-react';
import {
  getHardwareStatus,
  sendHardwareCommand,
  connectHardware,
  disconnectHardware,
} from '../services/api';
import { HardwareStatus } from '../types';

interface HardwarePageProps {
  lastWsEvent?: any;
}

export const HardwarePage: React.FC<HardwarePageProps> = ({ lastWsEvent }) => {
  const [hwStatus, setHwStatus] = useState<HardwareStatus | null>(null);
  const [serialLogs, setSerialLogs] = useState<string[]>([]);
  const [lastCommTime, setLastCommTime] = useState<string | null>(null);
  const [lastError, setLastError] = useState<string | null>(null);
  const [isProcessing, setIsProcessing] = useState<boolean>(false);
  const [feedback, setFeedback] = useState<string | null>(null);

  const logsEndRef = useRef<HTMLDivElement>(null);

  const loadStatus = async () => {
    try {
      const data = await getHardwareStatus();
      setHwStatus(data);
      if (data.connected) setLastCommTime(new Date().toLocaleTimeString());
    } catch (err: any) {
      setLastError(err.message || 'Status fetch failed');
    }
  };

  useEffect(() => {
    loadStatus();
    const interval = setInterval(loadStatus, 3000);
    return () => clearInterval(interval);
  }, []);

  useEffect(() => {
    if (!lastWsEvent) return;
    if (lastWsEvent.event === 'SERIAL_LOG_ENTRY') {
      const line = `[${new Date().toLocaleTimeString()}] ${lastWsEvent.data.message}`;
      setSerialLogs((prev) => [...prev.slice(-120), line]);
      setLastCommTime(new Date().toLocaleTimeString());
    } else if (lastWsEvent.event === 'DOOR_STATE_CHANGED') {
      loadStatus();
    }
  }, [lastWsEvent]);

  useEffect(() => {
    logsEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [serialLogs]);

  const handleCommand = async (cmd: 'UNLOCK' | 'LOCK' | 'PING' | 'STATUS' | 'TEST') => {
    setIsProcessing(true);
    setFeedback(null);
    setLastError(null);
    try {
      const res = await sendHardwareCommand(cmd);
      setFeedback(`${cmd}: ${res.message}`);
      setLastCommTime(new Date().toLocaleTimeString());
      loadStatus();
    } catch (err: any) {
      const msg = `${cmd} failed: ${err.message}`;
      setLastError(msg);
      setFeedback(msg);
    } finally {
      setIsProcessing(false);
    }
  };

  const handleConnect = async () => {
    try {
      setLastError(null);
      await connectHardware('AUTO');
      loadStatus();
    } catch (err: any) {
      setLastError(`Connection failed: ${err.message}`);
    }
  };

  const handleDisconnect = async () => {
    try {
      await disconnectHardware();
      loadStatus();
    } catch (err: any) {
      setLastError(`Disconnect failed: ${err.message}`);
    }
  };

  const isConnected = hwStatus?.connected ?? false;
  const isMock = hwStatus?.is_mock ?? false;
  const isUnlocked = hwStatus?.door_state === 'UNLOCKED';

  const nodes = [
    {
      name: 'Microphone Input',
      sub: 'Host PC (16 kHz PCM)',
      status: 'READY',
      icon: Mic,
      color: 'text-[#F59E0B]',
    },
    {
      name: 'ESP32 Controller',
      sub: isConnected ? (isMock ? 'SIMULATED SERIAL' : `${hwStatus?.com_port} @ ${hwStatus?.baud_rate}`) : 'DATA UNAVAILABLE',
      status: isConnected ? (isMock ? 'SIMULATED' : 'CONNECTED') : 'OFFLINE',
      icon: Cpu,
      color: !isConnected ? 'text-[#F04452]' : isMock ? 'text-[#F59E0B]' : 'text-[#27C78B]',
    },
    {
      name: '5V Relay (GPIO26)',
      sub: !isConnected ? 'DATA UNAVAILABLE' : isMock ? 'SIMULATED RELAY' : isUnlocked ? 'HIGH / ENERGIZED' : 'LOW / STANDBY',
      status: !isConnected ? 'DATA UNAVAILABLE' : isUnlocked ? 'ACTIVE' : 'IDLE',
      icon: Zap,
      color: !isConnected ? 'text-[#F04452]' : isUnlocked && !isMock ? 'text-[#27C78B]' : 'text-[#F59E0B]',
    },
    {
      name: '12V Solenoid Lock',
      sub: !isConnected ? 'DATA UNAVAILABLE' : hwStatus?.door_state || 'DATA UNAVAILABLE',
      status: !isConnected ? 'DATA UNAVAILABLE' : isUnlocked ? (isMock ? 'SIM OPEN' : 'UNLOCKED') : 'LOCKED',
      icon: isUnlocked ? Unlock : Lock,
      color: !isConnected ? 'text-[#F04452]' : isUnlocked && !isMock ? 'text-[#27C78B]' : 'text-[#F59E0B]',
    },
  ];

  return (
    <div className="space-y-6">
      <div className="pb-4 border-b border-white/[0.055]">
        <h2 className="text-lg font-semibold text-[#F2F3F5]">Hardware Diagnostics</h2>
        <p className="text-xs text-[#929BA7] mt-0.5">
          ESP32 serial communication, GPIO26 relay state, and live UART telemetry
        </p>
      </div>

      {/* System Communication Topology */}
      <div className="bg-[#11151B] border border-white/[0.055] rounded-xl p-5 space-y-3">
        <div className="text-[11px] font-mono uppercase tracking-wider text-[#626D79]">
          Communication Topology
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          {nodes.map((node, idx) => {
            const Icon = node.icon;
            return (
              <div key={node.name} className="flex items-center">
                <div className="flex-1 bg-[#090B0F] border border-white/[0.055] rounded-lg p-3.5 space-y-1.5">
                  <div className="flex items-center justify-between">
                    <Icon className={`w-4 h-4 ${node.color}`} />
                    <span className="text-[10px] font-mono text-[#929BA7]">{node.status}</span>
                  </div>
                  <div className="text-xs font-semibold text-[#F2F3F5]">{node.name}</div>
                  <div className="text-[11px] font-mono text-[#626D79] truncate">{node.sub}</div>
                </div>
                {idx < nodes.length - 1 && (
                  <ArrowRight className="hidden lg:block w-4 h-4 text-[#626D79] mx-1 shrink-0" />
                )}
              </div>
            );
          })}
        </div>
      </div>

      {feedback && (
        <div
          className={`px-4 py-3 rounded-xl border text-xs font-mono ${
            lastError
              ? 'bg-[#F04452]/10 border-[#F04452]/30 text-[#F04452]'
              : 'bg-[#171D25] border-[#F59E0B]/30 text-[#F2F3F5]'
          }`}
        >
          {feedback}
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div className="bg-[#11151B] border border-white/[0.055] rounded-xl p-5 space-y-4">
          <div className="flex items-center justify-between pb-3 border-b border-white/[0.055]">
            <div className="flex items-center space-x-2">
              <Radio className="w-4 h-4 text-[#F59E0B]" />
              <span className="text-xs font-semibold text-[#F2F3F5]">Serial Interface</span>
            </div>
            <span className="text-[10px] font-mono text-[#929BA7]">
              {isConnected ? (isMock ? 'SIMULATED' : 'PHYSICAL') : 'OFFLINE'}
            </span>
          </div>

          <div className="space-y-2 text-xs font-mono">
            <div className="flex justify-between">
              <span className="text-[#626D79]">Port:</span>
              <span className="text-[#F2F3F5]">{hwStatus?.com_port || 'DATA UNAVAILABLE'}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-[#626D79]">Baud:</span>
              <span className="text-[#F2F3F5]">
                {hwStatus?.baud_rate ? `${hwStatus.baud_rate} bps` : 'DATA UNAVAILABLE'}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-[#626D79]">Last Comm:</span>
              <span className="text-[#F2F3F5]">{lastCommTime || 'DATA UNAVAILABLE'}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-[#626D79]">Errors:</span>
              <span className={lastError ? 'text-[#F04452]' : 'text-[#929BA7]'}>
                {lastError ? 'FAULT' : 'NONE'}
              </span>
            </div>
          </div>

          {isConnected ? (
            <button
              onClick={handleDisconnect}
              className="w-full py-2 rounded-lg text-xs font-medium bg-[#F04452]/10 hover:bg-[#F04452]/20 text-[#F04452] border border-[#F04452]/30 cursor-pointer"
            >
              Disconnect
            </button>
          ) : (
            <button
              onClick={handleConnect}
              className="w-full py-2 rounded-lg text-xs font-semibold bg-[#F59E0B] hover:bg-[#FF8A26] text-[#090B0F] cursor-pointer"
            >
              Connect ESP32
            </button>
          )}
        </div>

        <div className="bg-[#11151B] border border-white/[0.055] rounded-xl p-5 space-y-4">
          <div className="flex items-center justify-between pb-3 border-b border-white/[0.055]">
            <span className="text-xs font-semibold text-[#F2F3F5]">Relay & Solenoid</span>
            <span className="text-[10px] font-mono text-[#929BA7]">
              {!isConnected ? 'DATA UNAVAILABLE' : hwStatus?.door_state}
            </span>
          </div>

          <div className="space-y-2 text-xs font-mono">
            <div className="flex justify-between">
              <span className="text-[#626D79]">Pin:</span>
              <span className="text-[#F2F3F5]">GPIO26</span>
            </div>
            <div className="flex justify-between">
              <span className="text-[#626D79]">Relay:</span>
              <span className="text-[#F2F3F5]">
                {!isConnected
                  ? 'DATA UNAVAILABLE'
                  : isMock
                  ? 'SIMULATED ONLY'
                  : isUnlocked
                  ? 'ENERGIZED (NO)'
                  : 'DE-ENERGIZED'}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-[#626D79]">Position:</span>
              <span className="text-[#F2F3F5]">
                {!isConnected ? 'DATA UNAVAILABLE' : isUnlocked ? '90° Open' : '10° Locked'}
              </span>
            </div>
          </div>

          <button
            onClick={() => handleCommand('TEST')}
            disabled={!isConnected || isProcessing}
            className="w-full py-2 rounded-lg text-xs font-medium bg-[#171D25] hover:bg-[#1C232D] text-[#F2F3F5] border border-white/[0.06] cursor-pointer disabled:opacity-40"
          >
            Run 3.0s Test Cycle
          </button>
        </div>

        <div className="bg-[#11151B] border border-white/[0.055] rounded-xl p-5 space-y-4">
          <div className="pb-3 border-b border-white/[0.055]">
            <span className="text-xs font-semibold text-[#F2F3F5]">Serial Commands</span>
          </div>

          <div className="grid grid-cols-2 gap-2">
            <button
              onClick={() => handleCommand('UNLOCK')}
              disabled={!isConnected || isProcessing}
              className="py-2 rounded-lg text-xs font-mono font-semibold bg-[#F59E0B] hover:bg-[#FF8A26] text-[#090B0F] cursor-pointer disabled:opacity-40"
            >
              UNLOCK
            </button>
            <button
              onClick={() => handleCommand('LOCK')}
              disabled={!isConnected || isProcessing}
              className="py-2 rounded-lg text-xs font-mono font-semibold bg-[#1C232D] hover:bg-[#232C38] text-[#F2F3F5] border border-white/[0.08] cursor-pointer disabled:opacity-40"
            >
              LOCK
            </button>
            <button
              onClick={() => handleCommand('PING')}
              disabled={!isConnected || isProcessing}
              className="py-2 rounded-lg text-xs font-mono bg-[#090B0F] hover:bg-[#171D25] text-[#929BA7] border border-white/[0.055] cursor-pointer disabled:opacity-40"
            >
              PING
            </button>
            <button
              onClick={() => handleCommand('STATUS')}
              disabled={!isConnected || isProcessing}
              className="py-2 rounded-lg text-xs font-mono bg-[#090B0F] hover:bg-[#171D25] text-[#929BA7] border border-white/[0.055] cursor-pointer disabled:opacity-40"
            >
              STATUS
            </button>
          </div>
        </div>
      </div>

      {/* Live UART Console */}
      <div className="bg-[#11151B] border border-white/[0.055] rounded-xl p-5 space-y-3">
        <div className="flex items-center justify-between pb-2 border-b border-white/[0.055]">
          <div className="flex items-center space-x-2">
            <Terminal className="w-4 h-4 text-[#F59E0B]" />
            <span className="text-xs font-semibold text-[#F2F3F5]">UART Stream</span>
          </div>
          <button
            onClick={() => setSerialLogs([])}
            className="text-xs text-[#929BA7] hover:text-white cursor-pointer"
          >
            Clear
          </button>
        </div>

        <div className="h-48 bg-[#090B0F] rounded-lg border border-white/[0.055] p-3.5 overflow-y-auto font-mono text-xs text-[#F59E0B]/85 space-y-1">
          {serialLogs.length === 0 ? (
            <div className="text-[#626D79]">Waiting for UART lines...</div>
          ) : (
            serialLogs.map((log, i) => <div key={i}>{log}</div>)
          )}
          <div ref={logsEndRef} />
        </div>
      </div>
    </div>
  );
};
