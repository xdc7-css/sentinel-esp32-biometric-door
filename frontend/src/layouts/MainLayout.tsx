import React, { useState, useEffect } from 'react';
import {
  LayoutDashboard,
  Users,
  UserPlus,
  History,
  Cpu,
  Settings,
  Shield,
  Menu,
  X,
} from 'lucide-react';
import { HardwareStatus } from '../types';

interface MainLayoutProps {
  activePage: string;
  onNavigate: (page: string) => void;
  isWsConnected: boolean;
  hardwareStatus?: HardwareStatus | null;
  children: React.ReactNode;
}

export const MainLayout: React.FC<MainLayoutProps> = ({
  activePage,
  onNavigate,
  isWsConnected,
  hardwareStatus,
  children,
}) => {
  const [currentTime, setCurrentTime] = useState<string>('');
  const [mobileMenuOpen, setMobileMenuOpen] = useState<boolean>(false);

  useEffect(() => {
    const updateTime = () => {
      setCurrentTime(
        new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })
      );
    };
    updateTime();
    const interval = setInterval(updateTime, 1000);
    return () => clearInterval(interval);
  }, []);

  const navItems = [
    { id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
    { id: 'users', label: 'Authorized Identities', icon: Users },
    { id: 'enroll', label: 'Enroll Identity', icon: UserPlus },
    { id: 'history', label: 'Access History', icon: History },
    { id: 'hardware', label: 'Hardware', icon: Cpu },
    { id: 'settings', label: 'Settings', icon: Settings },
  ];

  const isConnected = hardwareStatus?.connected ?? false;
  const isMock = hardwareStatus?.is_mock ?? false;
  const isLockedOut = hardwareStatus?.lockout_active ?? false;

  const handleSelectNav = (id: string) => {
    onNavigate(id);
    setMobileMenuOpen(false);
  };

  const SidebarContent = () => (
    <>
      <div>
        {/* Minimal Brand Header */}
        <div className="flex items-center space-x-3 px-2 pb-5 mb-4 border-b border-white/[0.055]">
          <div className="w-8 h-8 rounded-lg bg-[#171D25] border border-white/[0.08] flex items-center justify-center text-[#F59E0B]">
            <Shield className="w-4 h-4" />
          </div>
          <div>
            <div className="text-xs font-semibold tracking-[0.16em] text-[#F2F3F5]">SENTINEL</div>
            <div className="text-[11px] text-[#626D79]">Access Control</div>
          </div>
        </div>

        {/* Quiet Navigation Rail */}
        <nav className="space-y-1">
          {navItems.map((item) => {
            const Icon = item.icon;
            const isActive = activePage === item.id;
            return (
              <button
                key={item.id}
                onClick={() => handleSelectNav(item.id)}
                className={`relative w-full flex items-center space-x-3 px-3 py-2 rounded-lg text-[13px] font-medium transition-colors duration-150 cursor-pointer ${
                  isActive
                    ? 'bg-[#1C232D] text-[#F2F3F5]'
                    : 'text-[#929BA7] hover:bg-[#171D25]/70 hover:text-[#F2F3F5]'
                }`}
              >
                {isActive && (
                  <span className="absolute left-0 top-1.5 bottom-1.5 w-[2px] rounded-r bg-[#F59E0B]" />
                )}
                <Icon
                  className={`w-4 h-4 shrink-0 ${
                    isActive ? 'text-[#F59E0B]' : 'text-[#626D79]'
                  }`}
                />
                <span className="truncate">{item.label}</span>
              </button>
            );
          })}
        </nav>
      </div>

      {/* Minimal Sidebar Footer (Non-duplicative link state only) */}
      <div className="pt-3 border-t border-white/[0.055] px-2 flex items-center justify-between text-[11px] font-mono text-[#626D79]">
        <div className="flex items-center space-x-2">
          <span
            className={`w-1.5 h-1.5 rounded-full ${
              isWsConnected ? 'bg-[#27C78B]' : 'bg-[#F04452]'
            }`}
          />
          <span className="text-[#929BA7]">{isWsConnected ? 'Telemetry Live' : 'Offline'}</span>
        </div>
        <span>v2.0</span>
      </div>
    </>
  );

  return (
    <div className="flex h-screen w-screen bg-[#090B0F] text-[#F2F3F5] overflow-hidden font-sans">
      {/* Desktop Left Sidebar */}
      <aside className="hidden lg:flex w-56 bg-[#11151B] border-r border-white/[0.055] flex-col justify-between p-4 shrink-0">
        <SidebarContent />
      </aside>

      {/* Mobile Navigation Drawer */}
      {mobileMenuOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div
            className="fixed inset-0 bg-black/75 backdrop-blur-sm"
            onClick={() => setMobileMenuOpen(false)}
          />
          <aside className="relative w-60 max-w-[80vw] bg-[#11151B] border-r border-white/[0.08] flex flex-col justify-between p-4 z-10 h-full">
            <button
              onClick={() => setMobileMenuOpen(false)}
              className="absolute top-3 right-3 p-1.5 rounded-lg text-[#929BA7] hover:text-white hover:bg-[#1C232D]"
              aria-label="Close navigation"
            >
              <X className="w-4 h-4" />
            </button>
            <SidebarContent />
          </aside>
        </div>
      )}

      {/* Main Column */}
      <div className="flex-1 flex flex-col h-screen overflow-hidden min-w-0">
        {/* Compact Top Header with Subtle Separators */}
        <header className="h-14 bg-[#090B0F]/95 border-b border-white/[0.055] px-4 sm:px-6 flex items-center justify-between gap-4 shrink-0">
          <div className="flex items-center space-x-3 min-w-0">
            <button
              onClick={() => setMobileMenuOpen(true)}
              className="lg:hidden p-1.5 rounded-lg bg-[#11151B] border border-white/[0.055] text-[#929BA7] hover:text-white"
              aria-label="Open navigation"
            >
              <Menu className="w-4 h-4" />
            </button>

            <div className="flex items-center space-x-2.5 min-w-0">
              <span className="lg:hidden text-xs font-semibold tracking-[0.14em] text-[#F59E0B]">
                SENTINEL
              </span>
              <h1 className="text-sm font-medium text-[#F2F3F5] truncate">
                Authorized Voice-Controlled Door System
              </h1>
              <span className="hidden md:inline-block w-px h-3.5 bg-white/[0.1]" />
              <span
                className={`hidden md:inline-block text-[11px] font-mono uppercase tracking-wider ${
                  isLockedOut ? 'text-[#F04452]' : 'text-[#626D79]'
                }`}
              >
                {isLockedOut ? 'Lockout Active' : 'Biometric Security'}
              </span>
            </div>
          </div>

          <div className="flex items-center space-x-3 text-xs font-mono shrink-0">
            <div className="hidden sm:flex items-center space-x-2">
              <span
                className={`w-1.5 h-1.5 rounded-full ${
                  !isConnected
                    ? 'bg-[#F04452]'
                    : isMock
                    ? 'bg-[#F59E0B]'
                    : 'bg-[#27C78B]'
                }`}
              />
              <span className="text-[#929BA7]">
                {!isConnected
                  ? 'ESP32 Offline'
                  : isMock
                  ? 'ESP32 · SIMULATED'
                  : `${hardwareStatus?.com_port} · LIVE`}
              </span>
            </div>

            <span className="hidden sm:inline-block w-px h-3.5 bg-white/[0.08]" />

            <span className="text-[#929BA7] tabular-nums">{currentTime}</span>
          </div>
        </header>

        {/* Main Content Viewport */}
        <main className="flex-1 overflow-y-auto px-4 py-6 sm:px-6 lg:px-8">
          <div className="max-w-7xl mx-auto">{children}</div>
        </main>
      </div>
    </div>
  );
};
