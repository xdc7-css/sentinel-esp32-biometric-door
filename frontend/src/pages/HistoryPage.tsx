import React, { useState, useEffect, useMemo } from 'react';
import {
  Download,
  Search,
  CheckCircle2,
  XCircle,
  User,
  Lock,
  Unlock,
  AlertTriangle,
  Cpu,
} from 'lucide-react';
import { getAccessLogs } from '../services/api';
import { AccessLogItem } from '../types';

export const HistoryPage: React.FC = () => {
  const [logs, setLogs] = useState<AccessLogItem[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [filterType, setFilterType] = useState<string>('ALL');
  const [search, setSearch] = useState<string>('');
  const [startDate, setStartDate] = useState<string>('');
  const [endDate, setEndDate] = useState<string>('');

  const fetchLogs = async () => {
    try {
      setLoading(true);
      const params: any = { limit: 300 };
      if (filterType === 'GRANTED' || filterType === 'DENIED' || filterType === 'LOCKED_OUT') {
        params.decision = filterType;
      } else if (filterType === 'HARDWARE') {
        params.category = 'HARDWARE';
      }
      if (search) params.search = search;

      const data = await getAccessLogs(params);
      setLogs(data.logs);
    } catch {
      // ignore
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchLogs();
  }, [filterType, search]);

  const filteredLogs = useMemo(() => {
    return logs.filter((log) => {
      if (!startDate && !endDate) return true;
      const logDay = log.timestamp.slice(0, 10);
      if (startDate && logDay < startDate) return false;
      if (endDate && logDay > endDate) return false;
      return true;
    });
  }, [logs, startDate, endDate]);

  const handleExportCsv = () => {
    window.location.href = '/api/logs/export/csv';
  };

  const getEventBadge = (log: AccessLogItem) => {
    if (log.decision === 'GRANTED') {
      return {
        label: 'GRANTED',
        cls: 'bg-[#27C78B]/10 text-[#27C78B] border-[#27C78B]/30',
        icon: CheckCircle2,
      };
    }
    if (log.decision === 'LOCKED_OUT') {
      return {
        label: 'LOCKOUT',
        cls: 'bg-[#F04452]/15 text-[#F04452] border-[#F04452]/40',
        icon: AlertTriangle,
      };
    }
    if (log.event_category === 'HARDWARE') {
      if (log.decision === 'UNLOCK' || log.decision === 'OPEN') {
        return {
          label: `MANUAL ${log.decision}`,
          cls: 'bg-[#F59E0B]/10 text-[#F59E0B] border-[#F59E0B]/30',
          icon: Unlock,
        };
      }
      if (log.decision === 'LOCK' || log.decision === 'CLOSE') {
        return {
          label: `MANUAL ${log.decision}`,
          cls: 'bg-[#1C232D] text-[#F2F3F5] border-white/[0.12]',
          icon: Lock,
        };
      }
      return {
        label: log.decision,
        cls: 'bg-[#F59E0B]/10 text-[#F59E0B] border-[#F59E0B]/30',
        icon: Cpu,
      };
    }
    return {
      label: 'DENIED',
      cls: 'bg-[#F04452]/10 text-[#F04452] border-[#F04452]/30',
      icon: XCircle,
    };
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-white/[0.055]">
        <div>
          <h2 className="text-lg font-semibold text-[#F2F3F5]">Access History</h2>
          <p className="text-xs text-[#929BA7] mt-0.5">
            Multimodal security audit trail (Face, Voice, Liveness, Hardware ACK, Lockouts)
          </p>
        </div>

        <button
          onClick={handleExportCsv}
          className="inline-flex items-center space-x-2 px-3.5 py-2 rounded-lg text-xs font-medium bg-[#11151B] hover:bg-[#171D25] text-[#F2F3F5] border border-white/[0.07] cursor-pointer transition-colors"
        >
          <Download className="w-3.5 h-3.5 text-[#F59E0B]" />
          <span>Export CSV</span>
        </button>
      </div>

      {/* Filters & Search */}
      <div className="bg-[#11151B] p-3.5 rounded-xl border border-white/[0.055] flex flex-col lg:flex-row lg:items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1.5">
          {[
            { id: 'ALL', label: 'All' },
            { id: 'GRANTED', label: 'Granted' },
            { id: 'DENIED', label: 'Denied' },
            { id: 'HARDWARE', label: 'Manual / Hardware' },
            { id: 'LOCKED_OUT', label: 'Lockout' },
          ].map((tab) => (
            <button
              key={tab.id}
              onClick={() => setFilterType(tab.id)}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium cursor-pointer transition-colors border ${
                filterType === tab.id
                  ? 'bg-[#1C232D] border-[#F59E0B]/40 text-[#F59E0B]'
                  : 'bg-[#090B0F] border-white/[0.05] text-[#929BA7] hover:text-white'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <input
            type="date"
            value={startDate}
            onChange={(e) => setStartDate(e.target.value)}
            aria-label="Start date"
            className="bg-[#090B0F] border border-white/[0.055] rounded-lg px-2.5 py-1.5 text-xs font-mono text-[#F2F3F5] focus:outline-none focus:border-[#F59E0B]"
          />
          <span className="text-xs text-[#626D79]">—</span>
          <input
            type="date"
            value={endDate}
            onChange={(e) => setEndDate(e.target.value)}
            aria-label="End date"
            className="bg-[#090B0F] border border-white/[0.055] rounded-lg px-2.5 py-1.5 text-xs font-mono text-[#F2F3F5] focus:outline-none focus:border-[#F59E0B]"
          />

          <div className="relative w-full sm:w-56">
            <Search className="w-3.5 h-3.5 text-[#626D79] absolute left-3 top-2.5" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search name or detail..."
              className="w-full bg-[#090B0F] border border-white/[0.055] rounded-lg pl-8 pr-3 py-1.5 text-xs text-[#F2F3F5] placeholder:text-[#626D79] focus:outline-none focus:border-[#F59E0B]"
            />
          </div>
        </div>
      </div>

      {/* Audit Table */}
      <div className="bg-[#11151B] border border-white/[0.055] rounded-xl overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-[#090B0F]/60 border-b border-white/[0.055] text-[#626D79] font-mono text-[10px] uppercase tracking-wider">
              <tr>
                <th className="py-3 px-4">Timestamp</th>
                <th className="py-3 px-4">Photo</th>
                <th className="py-3 px-4">Identity</th>
                <th className="py-3 px-4">Mode</th>
                <th className="py-3 px-4">Event</th>
                <th className="py-3 px-4">Score</th>
                <th className="py-3 px-4">Biometrics & Liveness</th>
                <th className="py-3 px-4">ACK</th>
                <th className="py-3 px-4">Detail</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/[0.04]">
              {loading ? (
                <tr>
                  <td colSpan={9} className="py-10 text-center text-[#929BA7]">
                    Loading audit log...
                  </td>
                </tr>
              ) : filteredLogs.length === 0 ? (
                <tr>
                  <td colSpan={9} className="py-10 text-center text-[#929BA7]">
                    No audit records found.
                  </td>
                </tr>
              ) : (
                filteredLogs.map((log) => {
                  const isGranted = log.decision === 'GRANTED';
                  const badge = getEventBadge(log);
                  const BadgeIcon = badge.icon;
                  const isAuth = log.event_category.startsWith('AUTH');

                  return (
                    <tr key={log.log_id} className="hover:bg-[#171D25]/60 transition-colors">
                      <td className="py-3 px-4 font-mono text-[#F2F3F5] whitespace-nowrap text-[11px]">
                        {new Date(log.timestamp).toLocaleString([], {
                          month: 'short',
                          day: '2-digit',
                          hour: '2-digit',
                          minute: '2-digit',
                          second: '2-digit',
                        })}
                      </td>

                      <td className="py-3 px-4">
                        {isGranted && log.photo_url ? (
                          <img
                            src={log.photo_url}
                            alt={log.speaker_name}
                            className="w-8 h-9 object-cover rounded border border-[#27C78B]/40"
                          />
                        ) : (
                          <div className="w-8 h-9 rounded bg-[#090B0F] border border-white/[0.05] flex items-center justify-center text-[#626D79]">
                            <User className="w-3.5 h-3.5" />
                          </div>
                        )}
                      </td>

                      <td className="py-3 px-4">
                        <div className="font-medium text-[#F2F3F5]">{log.speaker_name}</div>
                        {log.student_id && (
                          <div className="text-[10px] font-mono text-[#929BA7]">
                            ID {log.student_id}
                          </div>
                        )}
                      </td>

                      <td className="py-3 px-4 font-mono text-[10px] text-[#FFB84D]">
                        {log.auth_mode || 'VOICE_ONLY'}
                      </td>

                      <td className="py-3 px-4">
                        <span
                          className={`inline-flex items-center px-2 py-0.5 rounded text-[10px] font-mono border ${badge.cls}`}
                        >
                          <BadgeIcon className="w-3 h-3 mr-1" />
                          {badge.label}
                        </span>
                      </td>

                      <td className="py-3 px-4 font-mono">
                        {isAuth ? (
                          <span className={isGranted ? 'text-[#27C78B]' : 'text-[#F04452]'}>
                            {(log.similarity_score * 100).toFixed(1)}%
                          </span>
                        ) : (
                          <span className="text-[#626D79]">—</span>
                        )}
                      </td>

                      <td className="py-3 px-4 font-mono text-[10px] text-[#929BA7] space-y-0.5">
                        {log.face_result && log.face_result !== 'N/A' && (
                          <div>F: {log.face_result}</div>
                        )}
                        {log.voice_result && log.voice_result !== 'N/A' && (
                          <div>V: {log.voice_result}</div>
                        )}
                        {log.liveness_status && log.liveness_status !== 'N/A' && (
                          <div>L: {log.liveness_status}</div>
                        )}
                      </td>

                      <td className="py-3 px-4 font-mono text-[#929BA7] text-[11px]">
                        {log.arduino_ack || '—'}
                      </td>

                      <td
                        className="py-3 px-4 text-[#929BA7] max-w-xs truncate"
                        title={log.result_detail || ''}
                      >
                        {log.result_detail || '—'}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
