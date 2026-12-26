'use client';
// ============================================================
// src/components/Layout/Navbar.tsx
// Top navigation bar with branding and a live status indicator
// for the FastAPI backend connection.
// ============================================================

import { useState, useEffect } from 'react';
import { Activity, Github, HelpCircle } from 'lucide-react';
import { apiClient } from '@/lib/api';
import { FinSearchLogo } from './FinSearchLogo';
import { HelpModal } from './HelpModal';
import styles from './Navbar.module.css';

export function Navbar() {
  const [apiStatus, setApiStatus] = useState<'checking' | 'online' | 'offline'>('checking');
  const [helpOpen, setHelpOpen] = useState(false);

  useEffect(() => {
    async function checkApi() {
      try {
        await apiClient.get('/health', { timeout: 3000 });
        setApiStatus('online');
      } catch {
        setApiStatus('offline');
      }
    }
    checkApi();
    const id = setInterval(checkApi, 30_000);
    return () => clearInterval(id);
  }, []);

  return (
    <>
      <nav className={styles.nav}>
        <div className={styles.inner}>
          {/* Brand */}
          <a href="/" className={styles.brand}>
            <span className={styles.brandIcon}><FinSearchLogo size={30} /></span>
            <span className={styles.brandName}>FinSearch</span>
            <span className={styles.brandTag}>Chart Search Engine</span>
          </a>

          {/* Right side */}
          <div className={styles.right}>
            {/* API status dot */}
            <div className={styles.statusPill} title={`Backend API: ${apiStatus}`}>
              <Activity size={12} />
              <span
                className={`${styles.statusDot} ${
                  apiStatus === 'online' ? styles.dotOnline :
                  apiStatus === 'offline' ? styles.dotOffline :
                  styles.dotChecking
                }`}
              />
              <span className={styles.statusLabel}>
                {apiStatus === 'checking' ? 'Connecting…' : apiStatus === 'online' ? 'Live' : 'Offline'}
              </span>
            </div>

            <button
              type="button"
              className={`${styles.helpBtn} ${helpOpen ? styles.helpBtnActive : ''}`}
              onClick={() => setHelpOpen((prev) => !prev)}
              aria-expanded={helpOpen}
              aria-controls="finsearch-help-dialog"
              aria-label="How FinSearch works and methodology"
              title="How it works & methodology"
            >
              <HelpCircle size={15} />
              <span className={styles.helpLabel}>Help</span>
            </button>

            <a
              href="https://github.com/amartyaamp/finsearch"
              target="_blank"
              rel="noopener noreferrer"
              className={styles.githubLink}
              aria-label="GitHub"
            >
              <Github size={18} />
            </a>
          </div>
        </div>
      </nav>

      <HelpModal isOpen={helpOpen} onClose={() => setHelpOpen(false)} />
    </>
  );
}
