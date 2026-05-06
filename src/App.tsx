import React, { useState, useEffect, useRef, useCallback } from 'react';
import {
  Heart, Shield, Eye, Zap, ArrowRight, Search, Activity, Globe,
  CheckCircle2, AlertTriangle, Clock, XCircle, MoreHorizontal,
  CloudUpload, Database, Terminal, Landmark, Menu, X, Verified,
  Map, Layers, Cpu, BarChart3, Loader2, LogIn, LogOut, Send,
  Sparkles, RefreshCw, CreditCard,
} from 'lucide-react';
import { motion, AnimatePresence } from 'motion/react';

// ─── API Service Layer ────────────────────────────────────────────────────────
const BASE = '/api'; // Relative URL — proxied to Flask via vite.config.ts in dev, served directly in production
type ApiBody = Record<string, unknown>;

const apiService = {
  get: async (path: string) => {
    const res = await fetch(`${BASE}${path}`, { credentials: 'include' });
    return res.json();
  },
  getNonce: async () => {
    const res = await fetch(`${BASE}/nonce`, { credentials: 'include' });
    return res.json();
  },
  post: async (path: string, body: ApiBody = {}) => {
    const payload: ApiBody = { ...body };
    if (!payload.nonce || !payload.timestamp) {
      const nonceRes = await apiService.getNonce();
      if (nonceRes.success) {
        payload.nonce = nonceRes.nonce;
        payload.timestamp = nonceRes.timestamp;
      }
    }
    const res = await fetch(`${BASE}${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'include',
      body: JSON.stringify(payload),
    });
    return res.json();
  },
  uploadFile: async (path: string, file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    const nonceRes = await apiService.getNonce();
    if (nonceRes.success) {
      fd.append('nonce', nonceRes.nonce);
      fd.append('timestamp', String(nonceRes.timestamp));
    }
    const res = await fetch(`${BASE}${path}`, {
      method: 'POST',
      body: fd,
      credentials: 'include',
    });
    return res.json();
  },
};

// ─── Types ────────────────────────────────────────────────────────────────────
type Screen = 'home' | 'donate' | 'ngo' | 'auditor' | 'explorer' | 'analytics';
interface ToastState { msg: string; type: 'success' | 'error'; }
interface Block { index: number; hash: string; donor: string; amount: number; cause: string; status: string; flagged?: boolean; flag_reason?: string; ngo_name?: string; proof?: any; timestamp?: string; }

// ─── Wallet State (lifted to App) ────────────────────────────────────────────


// ─── Animated Counter Hook ────────────────────────────────────────────────────
function useCounter(end: number, duration = 2000) {
  const [count, setCount] = useState(0);
  const ref = useRef<HTMLDivElement>(null);
  const started = useRef(false);
  useEffect(() => {
    started.current = false;
    setCount(0);
  }, [end]);
  useEffect(() => {
    if (end === 0) return;
    const el = ref.current;
    if (!el) return;
    const obs = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting && !started.current) {
        started.current = true;
        const start = performance.now();
        const step = (now: number) => {
          const p = Math.min((now - start) / duration, 1);
          setCount(Math.floor(p * end));
          if (p < 1) requestAnimationFrame(step);
        };
        requestAnimationFrame(step);
      }
    }, { threshold: 0.3 });
    obs.observe(el);
    return () => obs.disconnect();
  }, [end, duration]);
  return { count, ref };
}

// ─── Toast ────────────────────────────────────────────────────────────────────
function Toast({ msg, type, onClose }: { msg: string; type: 'success' | 'error'; onClose: () => void }) {
  useEffect(() => { const t = setTimeout(onClose, 4000); return () => clearTimeout(t); }, [onClose]);
  return (
    <motion.div initial={{ opacity: 0, y: 50 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: 50 }}
      className={`fixed bottom-6 right-6 z-[100] px-6 py-4 rounded-2xl shadow-2xl font-bold text-white flex items-center gap-3 ${type === 'success' ? 'bg-green-600' : 'bg-red-600'}`}>
      {type === 'success' ? <CheckCircle2 className="w-5 h-5" /> : <XCircle className="w-5 h-5" />}
      {msg}
      <button onClick={onClose} title="Close notification" className="ml-2 opacity-70 hover:opacity-100"><X className="w-4 h-4" /></button>
    </motion.div>
  );
}

// ─── StatCard ─────────────────────────────────────────────────────────────────
const StatCard: React.FC<{ label: string; end: number; suffix: string; prefix: string; delay: number; loading?: boolean }> = ({ label, end, suffix, prefix, delay, loading }) => {
  const c = useCounter(end, 2000 + delay);
  return (
    <motion.div ref={c.ref} initial={{ opacity: 0, y: 30 }} whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true }} transition={{ delay: delay / 1000 }}
      className="bg-white p-8 rounded-2xl text-center shadow-sm border border-outline-variant/10 hover:shadow-lg hover:-translate-y-1 transition-all duration-300">
      {loading ? (
        <div className="flex justify-center mb-2"><Loader2 className="w-8 h-8 text-primary animate-spin" /></div>
      ) : (
        <p className="text-primary text-5xl font-extrabold mb-2">{prefix}{c.count.toLocaleString()}{suffix}</p>
      )}
      <p className="text-on-surface-variant font-bold uppercase tracking-widest text-xs">{label}</p>
    </motion.div>
  );
};



// ─── Navbar ───────────────────────────────────────────────────────────────────
const Navbar: React.FC<{ currentScreen: Screen; setScreen: (s: Screen) => void }> = ({ currentScreen, setScreen }) => {
  const [isMenuOpen, setIsMenuOpen] = useState(false);
  const navItems: { label: string; screen: Screen }[] = [
    { label: 'Impact Explorer', screen: 'home' },
    { label: 'Donate', screen: 'donate' },
    { label: 'NGO Dashboard', screen: 'ngo' },
    { label: 'Auditor Hub', screen: 'auditor' },
    { label: 'Network Explorer', screen: 'explorer' },
    { label: 'Analytics', screen: 'analytics' },
  ];
  return (
    <nav className="sticky top-0 z-50 glass-nav">
      <div className="max-w-7xl mx-auto px-6 py-4 flex justify-between items-center">
        <div className="flex items-center gap-3 cursor-pointer" onClick={() => setScreen('home')}>
          <img src="https://lh3.googleusercontent.com/aida-public/AB6AXuDqHIx2iXjBYA4l6-3V3Q4bQI7ukOg4VJVqW8jWKp94A4NW_LDAZjFIGvGKmvm7adGfom-Bq6PepjZkJUQDUj_Xo6UDaloQ-0mG8m_ne9rMssvrOlAuAAZYNlSASksXfWSbiu4YZsqSmFd8tApoPyLEXh-eKCW4cszGZOisxcx8x4BAYyJ4OHIiFtVG5sNfHXu4GPI9nwYHQRSkYe8PUQLTnj1hvvMey-p9NA7zMnM8w5U9YMH8FhyvQgH122ocpEV32ETjoBCw99Bj" alt="ClearGive Logo" className="w-8 h-8 rounded" />
          <span className="text-2xl font-bold tracking-tighter font-syne">ClearGive</span>
        </div>
        <div className="hidden md:flex items-center gap-8">
          {navItems.map(item => (
            <button key={item.screen} onClick={() => setScreen(item.screen)}
              className={`text-sm font-medium transition-all duration-300 pb-1 border-b-2 ${currentScreen === item.screen ? 'text-primary border-primary font-bold' : 'text-on-surface-variant/60 border-transparent hover:text-primary hover:border-primary/40'}`}>
              {item.label}
            </button>
          ))}
        </div>
        <div className="flex items-center gap-4">
          <button className="md:hidden" onClick={() => setIsMenuOpen(!isMenuOpen)}>
            {isMenuOpen ? <X /> : <Menu />}
          </button>
        </div>
      </div>
      <AnimatePresence>
        {isMenuOpen && (
          <motion.div initial={{ opacity: 0, y: -20 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -20 }}
            className="md:hidden bg-white border-b border-outline-variant/20 px-6 py-4 flex flex-col gap-4">
            {navItems.map(item => (
              <button key={item.screen} onClick={() => { setScreen(item.screen); setIsMenuOpen(false); }}
                className={`text-left py-2 text-lg font-medium ${currentScreen === item.screen ? 'text-primary' : 'text-on-surface-variant'}`}>
                {item.label}
              </button>
            ))}
          </motion.div>
        )}
      </AnimatePresence>
    </nav>
  );
};

// ─── Footer ───────────────────────────────────────────────────────────────────
const Footer = () => (
  <footer className="bg-slate-900 text-white rounded-t-3xl mt-20">
    <div className="max-w-7xl mx-auto px-8 py-16 grid grid-cols-1 md:grid-cols-4 gap-12">
      <div className="space-y-4">
        <span className="text-2xl font-bold font-syne">ClearGive</span>
        <p className="text-slate-400 text-sm leading-relaxed">The world's first open-ledger platform for hyper-accountable philanthropy. Radical transparency in every cent.</p>
        <div className="flex gap-4 pt-4">
          <div className="w-10 h-10 rounded-full bg-white/5 flex items-center justify-center hover:bg-primary transition-colors cursor-pointer"><Globe className="w-5 h-5" /></div>
          <div className="w-10 h-10 rounded-full bg-white/5 flex items-center justify-center hover:bg-primary transition-colors cursor-pointer"><Terminal className="w-5 h-5" /></div>
        </div>
      </div>
      <div className="space-y-4">
        <h4 className="text-primary-container font-bold text-xs uppercase tracking-widest">Platform</h4>
        <nav className="flex flex-col gap-2 text-slate-400 text-sm">
          <a href="#" className="hover:text-white transition-colors">Impact Ledger</a>
          <a href="#" className="hover:text-white transition-colors">NGO Directory</a>
          <a href="#" className="hover:text-white transition-colors">Audit Protocol</a>
        </nav>
      </div>
      <div className="space-y-4">
        <h4 className="text-primary-container font-bold text-xs uppercase tracking-widest">Resources</h4>
        <nav className="flex flex-col gap-2 text-slate-400 text-sm">
          <a href="#" className="hover:text-white transition-colors">About</a>
          <a href="#" className="hover:text-white transition-colors">Privacy</a>
          <a href="#" className="hover:text-white transition-colors">Contact</a>
        </nav>
      </div>
      <div className="space-y-4">
        <h4 className="text-primary-container font-bold text-xs uppercase tracking-widest">Newsletter</h4>
        <div className="relative">
          <input type="email" placeholder="Your email" className="w-full bg-white/5 border border-white/10 rounded-xl px-4 py-3 text-white focus:outline-none focus:ring-2 focus:ring-primary" />
          <button className="absolute right-2 top-2 bottom-2 px-4 bg-primary rounded-lg font-bold text-xs uppercase">Join</button>
        </div>
        <p className="text-slate-500 text-xs">© 2026 ClearGive. Radical Transparency in Philanthropy.</p>
      </div>
    </div>
  </footer>
);

// ─── HomeScreen ───────────────────────────────────────────────────────────────
const HomeScreen: React.FC<{ setScreen: (s: Screen) => void }> = ({ setScreen }) => {
  const [stats, setStats] = useState<{ total_donations: number; total_amount: number; total_beneficiaries: number; verified: number } | null>(null);
  const [statsLoading, setStatsLoading] = useState(true);
  const [statsError, setStatsError] = useState(false);

  const fetchStats = useCallback(() => {
    setStatsLoading(true);
    setStatsError(false);
    apiService.get('/stats')
      .then(res => { if (res.success || res.total_donations !== undefined) setStats(res); else setStatsError(true); })
      .catch(() => setStatsError(true))
      .finally(() => setStatsLoading(false));
  }, []);

  useEffect(() => { fetchStats(); }, [fetchStats]);

  const statItems = [
    { label: 'Donations Recorded', end: stats?.total_donations ?? 0, suffix: '', prefix: '', delay: 0 },
    { label: 'Total Amount (₹)', end: Math.round((stats?.total_amount ?? 0) / 100000), suffix: 'L+', prefix: '₹', delay: 300 },
    { label: 'Lives Impacted', end: stats?.total_beneficiaries ?? 0, suffix: '+', prefix: '', delay: 600 },
    { label: 'Verified Donations', end: stats?.verified ?? 0, suffix: '', prefix: '', delay: 900 },
  ];

  return (
    <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="space-y-24">
      {/* Hero */}
      <section className="max-w-7xl mx-auto px-6 pt-12 flex flex-col-reverse lg:flex-row gap-16 lg:gap-12 items-center overflow-hidden">
        <div className="space-y-8 w-full lg:w-1/2 min-w-0 relative z-10">
          <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.1 }}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-full bg-primary/10 border border-primary/20 text-primary font-bold text-sm">
            <Sparkles className="w-4 h-4 animate-pulse" /> RADICAL TRANSPARENCY
          </motion.div>
          <motion.h1 initial={{ opacity: 0, y: 30 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.2, duration: 0.7 }}
            className="text-4xl sm:text-5xl lg:text-5xl xl:text-6xl font-extrabold leading-[1.1] tracking-tighter">
            Transparent <br /><span className="text-primary">Charitable Giving</span>
          </motion.h1>
          <motion.p initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.4 }}
            className="text-lg text-on-surface-variant max-w-lg font-medium leading-relaxed">
            Track every donation on blockchain. Verify impact independently. We bridge the gap between global donors and local needs with immutable proof.
          </motion.p>
          <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.6 }} className="flex flex-col sm:flex-row gap-4">
            <button onClick={() => setScreen('donate')}
              className="group px-8 py-4 bg-primary text-white rounded-xl font-bold text-lg hover:shadow-xl hover:shadow-primary/20 transition-all active:scale-95 flex items-center gap-2">
              Start Donating <ArrowRight className="w-5 h-5 group-hover:translate-x-1 transition-transform" />
            </button>
            <button onClick={() => setScreen('explorer')}
              className="px-8 py-4 bg-surface-container-low text-primary border border-primary/10 rounded-xl font-bold text-lg hover:bg-surface-container-high transition-all">
              View Live Ledger
            </button>
          </motion.div>
        </div>
        <motion.div initial={{ opacity: 0, scale: 0.9 }} animate={{ opacity: 1, scale: 1 }} transition={{ delay: 0.3, duration: 0.8 }}
          className="relative w-full lg:w-5/12 flex-shrink-0">
          <div className="aspect-[4/5] max-h-[500px] rounded-[2rem] overflow-hidden shadow-2xl relative group">
            <motion.img animate={{ y: [0, -15, 0] }} transition={{ duration: 6, repeat: Infinity, ease: 'easeInOut' }}
              src="https://lh3.googleusercontent.com/aida-public/AB6AXuDYf8NGYDuJ6vRk-L1K73ZX6jROTsB8dT9tJeZXVHOsj7fuNqRFoJnf4EPmWL8MIL7r4e_89KzW4HwgkVHRNO82jVrnnQSyr2KkD6Iw1B8PVhvqkOp8yZ4NdbmTUwsJrw0DwBAihSaixyMVVTceUHAGhIjku3TvZHMqb7G6a8aVtVUC9YjhUNp_7STr88jH-dsURTwBpkmWTKmTQS4ebBxzmf1pUDdKrUolmhiN8kxf0imFBWX69KcmqmVKDK1a3cL73sMdWUIJFz-D"
              alt="Impact" className="w-full h-full object-cover transition-transform duration-700 group-hover:scale-105" referrerPolicy="no-referrer" />
            <div className="absolute inset-0 bg-gradient-to-t from-black/60 to-transparent" />
            <div className="absolute bottom-8 left-8 right-8 p-6 bg-white/10 backdrop-blur-md rounded-2xl border border-white/20">
              <p className="text-white font-syne font-bold text-xl mb-1">Impact Verified</p>
              <p className="text-white/80 text-sm">Transaction #0x4f2...9a verified by Global Auditor Network.</p>
            </div>
          </div>
        </motion.div>
      </section>

      {/* Stats — dynamic from /api/stats */}
      <section className="bg-surface-container-low py-24">
        <div className="max-w-7xl mx-auto px-6">
          <div className="text-center mb-16">
            <h2 className="text-4xl font-bold mb-4">Our Global Impact</h2>
            <p className="text-on-surface-variant max-w-2xl mx-auto">Real-time data synced directly from the blockchain ledger, reflecting every life changed.</p>
          </div>
          {statsError ? (
            <div className="text-center py-12 space-y-4">
              <AlertTriangle className="w-12 h-12 text-amber-500 mx-auto" />
              <p className="text-on-surface-variant font-medium">Could not load live stats — backend may be offline.</p>
              <button onClick={fetchStats} className="px-6 py-3 bg-primary text-white rounded-xl font-bold text-sm hover:shadow-lg transition-all flex items-center gap-2 mx-auto">
                <RefreshCw className="w-4 h-4" /> Retry
              </button>
            </div>
          ) : (
            <div className="grid grid-cols-2 md:grid-cols-4 gap-8">
              {statItems.map((stat, i) => (
                <StatCard key={i} loading={statsLoading} label={stat.label} end={stat.end} suffix={stat.suffix} prefix={stat.prefix} delay={stat.delay} />
              ))}
            </div>
          )}
        </div>
      </section>

      {/* Trust Built on Math */}
      <section className="max-w-7xl mx-auto px-6 grid lg:grid-cols-2 gap-20 items-center py-12">
        <div className="grid grid-cols-2 gap-4">
          {[
            { icon: <Globe />, title: 'Decentralized Trust', desc: 'No single entity controls the funds. Every node verifies the flow.' },
            { icon: <Shield />, title: 'Immutable Proof', desc: 'Records cannot be altered, deleted, or hidden from the public.' },
            { icon: <Eye />, title: 'Real-time Audits', desc: '24/7 visibility into exactly where every dollar is deployed.' },
            { icon: <Zap />, title: 'Direct Flow', desc: 'Bypassing excessive middle-man fees via smart contracts.' },
          ].map((item, i) => (
            <motion.div key={i} initial={{ opacity: 0, y: 30 }} whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }} transition={{ delay: i * 0.1 }}
              className={`bg-surface-container p-6 rounded-2xl border-l-4 border-primary hover:shadow-lg hover:-translate-y-1 transition-all duration-300 ${i % 2 !== 0 ? 'mt-8' : ''}`}>
              <div className="text-primary mb-4">{item.icon}</div>
              <h4 className="font-bold text-lg mb-2">{item.title}</h4>
              <p className="text-sm text-on-surface-variant">{item.desc}</p>
            </motion.div>
          ))}
        </div>
        <motion.div initial={{ opacity: 0, x: 30 }} whileInView={{ opacity: 1, x: 0 }} viewport={{ once: true }} className="space-y-6">
          <h2 className="text-5xl font-extrabold leading-tight">Trust Built <br /> on Math.</h2>
          <p className="text-xl text-on-surface-variant">
            We replace blind faith with cryptographic certainty. ClearGive leverages blockchain to ensure that your intent as a donor is mathematically guaranteed to reach the final destination.
          </p>
          <div className="pt-6 opacity-20">
            <img src="https://lh3.googleusercontent.com/aida-public/AB6AXuD5x3NiM8_rgH5X8QEelZ7CRfSVrExzVWnfUb0AykTxYYwghBPQOi4DRET9vVR-6G0tmEsh4IzU1tehUFjuomEzPvk_Yxix2MWz8sqtpM_1UxSd7YfBU-frrRAfXMNVyO7_-zlMCNLyLt9B53AJwDWwDp8KvfjGEsjLBJKah-ZozfqpbjsSSmWrg_-N7wfOpGWEfKrhuLvBXYTz7hgF6ViiVsRNIVRx6j8Iezv9GFnLDM0O6CEeI_3yrtySsoIWepz49IwIIHzGyRU1" alt="Blockchain Diagram" className="w-24 h-24 object-contain" />
          </div>
        </motion.div>
      </section>

      {/* CTA Blocks */}
      <section className="bg-slate-900 py-24">
        <div className="max-w-7xl mx-auto px-6 grid md:grid-cols-3 gap-8">
          {[
            { icon: <Heart />, title: 'For Donors', desc: 'Empower change with confidence. Browse verified causes and track your impact.', color: 'bg-primary-container', btn: 'Start Donating', screen: 'donate' as Screen },
            { icon: <Landmark />, title: 'For NGOs', desc: 'Scale your operations with radical honesty. Onboard your mission to the future.', color: 'bg-tertiary-container', btn: 'NGO Dashboard', screen: 'ngo' as Screen },
            { icon: <CheckCircle2 />, title: 'For Auditors', desc: 'Join the network of independent verifiers ensuring the integrity of the ecosystem.', color: 'bg-white/10', btn: 'Auditor Hub', screen: 'auditor' as Screen },
          ].map((card, i) => (
            <motion.div key={i} initial={{ opacity: 0, y: 40 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }} transition={{ delay: i * 0.15 }}
              className="group glass-card p-10 rounded-[2rem] hover:bg-white/10 transition-all">
              <div className={`w-16 h-16 rounded-2xl ${card.color} flex items-center justify-center mb-8 group-hover:scale-110 transition-transform`}>
                {React.cloneElement(card.icon as React.ReactElement<any>, { className: 'w-8 h-8 text-white' })}
              </div>
              <h3 className="text-white text-2xl font-bold mb-4">{card.title}</h3>
              <p className="text-slate-400 mb-8">{card.desc}</p>
              <button onClick={() => setScreen(card.screen)}
                className={`w-full py-4 ${card.color === 'bg-white/10' ? 'bg-white/10 text-white' : card.color + ' text-white'} font-bold rounded-xl active:scale-95 transition-all hover:shadow-lg`}>
                {card.btn}
              </button>
            </motion.div>
          ))}
        </div>
      </section>

      {/* Impact Gallery */}
      <section className="max-w-7xl mx-auto px-6 py-12">
        <div className="flex flex-col md:flex-row justify-between items-end mb-16 gap-6">
          <h2 className="text-5xl font-extrabold max-w-xl text-on-surface">Every story verified on the ledger.</h2>
          <button onClick={() => setScreen('explorer')}
            className="text-primary font-bold flex items-center gap-2 group hover:bg-surface-container-low px-4 py-2 rounded-xl transition-colors">
            Explore all impact stories <ArrowRight className="group-hover:translate-x-1 transition-transform" />
          </button>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-12 gap-8">
          <div className="md:col-span-7 h-[400px] md:h-[550px] rounded-[2.5rem] overflow-hidden relative group shadow-lg hover:shadow-2xl hover:shadow-primary/20 transition-all duration-500">
            <motion.img animate={{ y: [0, -15, 0] }} transition={{ duration: 6, repeat: Infinity, ease: 'easeInOut' }}
              src="https://lh3.googleusercontent.com/aida-public/AB6AXuDz5iPnhhPbqiyCAei6eflk02td5NanRChVSHnYPpJ81TdZmh-HqN24i3HzDNXYIKC5dLmxi4RX3LuvNqmYX0v-k2epS26YcV6CaGnWAnXRwxJbImKpakgLJW_3cQfVtD3CK_k7dOIUKuoiMkRanLzvf2AC6sN0PiPNvjW-i0KmESKCwhxjNDq_m0slhe0Jq4d_YVO_uflWg_07wZQnIAUrzEnoFdEriCcPYQtIIjV3vyjHl6jZV-QIvP7l-CbkhzDH1j0N4wZ62GLo"
              alt="Water" className="w-full h-full object-cover transition-transform duration-700 group-hover:scale-105" referrerPolicy="no-referrer" />
            <div className="absolute inset-0 bg-gradient-to-t from-slate-900/90 via-slate-900/30 to-transparent" />
            <div className="absolute bottom-0 left-0 p-8 w-full text-white z-10">
              <span className="bg-primary/90 backdrop-blur-sm px-4 py-1.5 rounded-lg text-[10px] font-bold uppercase tracking-widest mb-4 inline-block shadow border border-white/20">Water Initiative</span>
              <h4 className="text-4xl font-extrabold tracking-tight">Clean Water for 50 Families</h4>
            </div>
          </div>
          <div className="md:col-span-5 grid grid-rows-2 gap-8 h-[400px] md:h-[550px]">
            {[
              { src: "https://lh3.googleusercontent.com/aida-public/AB6AXuDIhqqD8tt_Wiq2T39jXMkaqdsAf7k_HFD3VrKolGPrrKHIKgeEvzdxD5T5VQes1w8rdObsB7NoBuaMYb7HEQilwuQmxhwA9rMr25jqnRZDLGGk3HTBT2fjz3Ae4nGRWISlTN7dVT9eNWcMelfPfS6oyJdbYLh5DxCTTh2cVdNNk-iKI-eHLFtY2QvwZygd_3z_FMs8LYVrprtZ0h6jkj2oK79IFopgcej8D2DFHa9z69HBqw5eQqQAIp0TosOFxNKZ6fyNBiKxKs0Z", title: 'Rural Clinic Supply' },
              { src: "https://lh3.googleusercontent.com/aida-public/AB6AXuA4c2-JOB3RBWaGYLf5wHRwIyFZ_cfksPOoszYb6zOmvSyrxyzzpTnsqZ23BPKI3oohddRGZVpJFHYDfov8A5Ep1zsc697xgVH7ci3-4PWX9uNVGDlvMYtW1OJmVJmDTTrAg6sFIiutrToWPOrfiLjYlRcN6EwpAsd_SA46P5cGWDF7l_RTZNjoSO4I9436e0YjIByS1QnVb_-h9jSoi9gEqYI8BpVjHeTT_YPZST_BvSphpcp6yXNORW0lqMXrXyMQdDRwULYYk0wC", title: 'Emergency Response' },
            ].map((img, i) => (
              <div key={i} className="rounded-[2.5rem] overflow-hidden relative group shadow-lg hover:shadow-xl transition-all duration-500">
                <motion.img animate={{ y: [0, -15, 0] }} transition={{ duration: 6, repeat: Infinity, ease: 'easeInOut', delay: i * 2 }}
                  src={img.src} alt={img.title} className="w-full h-full object-cover transition-transform duration-700 group-hover:scale-105" referrerPolicy="no-referrer" />
                <div className="absolute inset-0 bg-gradient-to-t from-slate-900/90 via-slate-900/30 to-transparent" />
                <div className="absolute bottom-0 left-0 p-8 w-full text-white z-10">
                  <h4 className="text-2xl font-bold tracking-tight">{img.title}</h4>
                </div>
              </div>
            ))}
          </div>
        </div>
      </section>
    </motion.div>
  );
};

// ─── DonateScreen ─────────────────────────────────────────────────────────────
const DonateScreen: React.FC = () => {
  const [amount, setAmount] = useState('');
  const [cause, setCause] = useState('Education');
  const [impact, setImpact] = useState('');
  const [name, setName] = useState('');
  const [pin, setPin] = useState('');
  const [email, setEmail] = useState('');
  const [donorId, setDonorId] = useState('');
  const [trackName, setTrackName] = useState('');
  const [trackPin, setTrackPin] = useState('');
  const [loading, setLoading] = useState(false);
  const [toast, setToast] = useState<ToastState | null>(null);
  const [donations, setDonations] = useState<Block[]>([]);
  const [ngos, setNgos] = useState<any[]>([]);
  const [selNgo, setSelNgo] = useState('');
  // Live Ledger — now fetched dynamically
  const [liveBlocks, setLiveBlocks] = useState<Block[]>([]);
  const [liveLoading, setLiveLoading] = useState(true);
  const [paymentStage, setPaymentStage] = useState('');

  // Fetch NGOs and live chain on mount
  useEffect(() => {
    apiService.get('/ngos')
      .then(d => { if (d.ngos) setNgos(d.ngos); })
      .catch(() => setToast({ msg: 'Could not load NGO list — backend may be offline', type: 'error' }));

    apiService.get('/chain')
      .then(res => {
        if (res.success) {
          const real = (res.chain || []).filter((b: Block) => b.index > 0 && b.donor !== 'SYSTEM' && b.donor !== 'IMPACT_PROOF' && b.donor !== 'VERIFIED');
          setLiveBlocks(real.slice(-5).reverse());
        }
      })
      .catch(() => setToast({ msg: 'Could not load live ledger — backend may be offline', type: 'error' }))
      .finally(() => setLiveLoading(false));
  }, []);

  // Refresh live ledger — used after donation and on auto-refresh
  const refreshLedger = useCallback(() => {
    apiService.get('/chain')
      .then(res => {
        if (res.success) {
          const real = (res.chain || []).filter((b: Block) => b.index > 0 && b.donor !== 'SYSTEM');
          setLiveBlocks(real.slice(-5).reverse());
        }
      }).catch(() => { });
  }, []);

  // Auto-refresh ledger every 10 seconds so live data stays current
  useEffect(() => {
    const interval = setInterval(refreshLedger, 10000);
    return () => clearInterval(interval);
  }, [refreshLedger]);

  const handleRegister = async () => {
    if (!name || !pin) { setToast({ msg: 'Name and PIN required', type: 'error' }); return; }
    setLoading(true);
    try {
      const res = await apiService.post('/donor/register', { name, pin, email });
      if (res.success) { setDonorId(res.donor_id); setToast({ msg: `Registered! Your ID: ${res.donor_id}`, type: 'success' }); }
      else setToast({ msg: res.error || 'Registration failed', type: 'error' });
    } catch { setToast({ msg: 'Server error', type: 'error' }); }
    setLoading(false);
  };

  const handleDonate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!donorId) { setToast({ msg: 'Register first to get your Donor ID', type: 'error' }); return; }
    if (!amount || Number(amount) <= 0) { setToast({ msg: 'Enter a valid amount', type: 'error' }); return; }
    
    setLoading(true);
    setPaymentStage('Simulating Secure Payment Gateway...');
    
    // Simulate Razorpay / fiat transaction delay
    setTimeout(async () => {
      try {
        setPaymentStage('Securing block on ledger...');
        const nonceRes = await apiService.getNonce();
        if (!nonceRes.success) { setToast({ msg: 'Failed to get security token', type: 'error' }); setLoading(false); setPaymentStage(''); return; }
        const ngo = ngos.find(n => n.ngo_id === selNgo);
        const res = await apiService.post('/donate', {
          donor_id: donorId, amount: Number(amount), cause,
          impact: impact || `Supporting ${cause}`,
          ngo_id: selNgo || undefined, ngo_name: ngo?.name, email,
          nonce: nonceRes.nonce, timestamp: nonceRes.timestamp,
        });
        if (res.success) {
          setToast({ msg: `₹${Number(amount).toLocaleString()} donated! Block #${res.block_index}`, type: 'success' });
          setAmount(''); setImpact('');
          refreshLedger();
        } else setToast({ msg: res.error || 'Donation failed', type: 'error' });
      } catch { setToast({ msg: 'Server error', type: 'error' }); }
      setLoading(false);
      setPaymentStage('');
    }, 1200);
  };

  const handleTrack = async () => {
    const lookupName = trackName || name;
    const lookupPin = trackPin || pin;
    if (!lookupName || !lookupPin) { setToast({ msg: 'Enter donor name and PIN', type: 'error' }); return; }
    setLoading(true);
    try {
      const res = await apiService.post('/donor/track', { name: lookupName, pin: lookupPin });
      if (res.success) { setDonations(res.donations || []); setToast({ msg: `Found ${res.count} donations`, type: 'success' }); }
      else setToast({ msg: res.error || 'Not found', type: 'error' });
    } catch { setToast({ msg: 'Server error', type: 'error' }); }
    setLoading(false);
  };

  const statusColor = (status: string, flagged?: boolean) => {
    if (status === 'verified') return 'text-green-600 bg-green-50';
    if (status === 'utilized') return 'text-blue-600 bg-blue-50';
    if (flagged) return 'text-red-600 bg-red-50';
    return 'text-amber-600 bg-amber-50';
  };

  return (
    <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: 20 }}
      className="max-w-7xl mx-auto px-6 py-12 space-y-12">
      <AnimatePresence>{toast && <Toast msg={toast.msg} type={toast.type} onClose={() => setToast(null)} />}</AnimatePresence>

      <header>
        <motion.h1 initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }}
          className="text-5xl md:text-7xl font-extrabold tracking-tighter mb-6 leading-none">
          Immutable <span className="text-primary-container">Giving.</span>
        </motion.h1>
        <p className="text-on-surface-variant text-xl max-w-2xl leading-relaxed font-light">
          Your contributions are etched onto the ledger of progress. High-precision philanthropy powered by transparent blockchain technology.
        </p>
      </header>

      <div className="grid lg:grid-cols-12 gap-12">
        <div className="lg:col-span-7 space-y-12">
          {/* Register */}
          {!donorId && (
            <motion.section initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }}
              className="bg-white p-8 rounded-xl shadow-sm border border-outline-variant/15">
              <div className="flex items-center gap-3 mb-6"><LogIn className="text-primary" /><h2 className="text-2xl font-bold">Register as Donor</h2></div>
              <div className="grid md:grid-cols-3 gap-4 mb-4">
                <input value={name} onChange={e => setName(e.target.value)} placeholder="Your Name" className="px-4 py-4 bg-surface-container-low rounded-xl focus:ring-2 focus:ring-primary font-medium" />
                <input value={pin} onChange={e => setPin(e.target.value)} placeholder="PIN (4 or 6 digits)" type="password" className="px-4 py-4 bg-surface-container-low rounded-xl focus:ring-2 focus:ring-primary font-medium" />
                <input value={email} onChange={e => setEmail(e.target.value)} placeholder="Email (optional)" className="px-4 py-4 bg-surface-container-low rounded-xl focus:ring-2 focus:ring-primary font-medium" />
              </div>
              <button onClick={handleRegister} disabled={loading}
                className="w-full bg-primary text-white py-4 rounded-xl font-bold text-lg hover:shadow-lg transition-all active:scale-[0.98] flex items-center justify-center gap-2 disabled:opacity-50">
                {loading ? <Loader2 className="w-5 h-5 animate-spin" /> : <Send className="w-5 h-5" />}
                Register & Get Donor ID
              </button>
            </motion.section>
          )}

          {donorId && (
            <motion.div initial={{ opacity: 0, scale: 0.95 }} animate={{ opacity: 1, scale: 1 }}
              className="p-4 bg-green-50 border border-green-200 rounded-xl flex items-center gap-3">
              <CheckCircle2 className="text-green-600 w-6 h-6 flex-shrink-0" />
              <div>
                <p className="font-bold text-green-800">Donor ID: <span className="font-mono">{donorId}</span></p>
                <p className="text-green-600 text-sm">Save this ID to track your donations</p>
              </div>
            </motion.div>
          )}

          {/* Donate Form */}
          <section className="bg-white p-8 rounded-xl shadow-sm border border-outline-variant/15">
            <div className="flex items-center gap-3 mb-8"><Heart className="text-primary" /><h2 className="text-2xl font-bold">Donate Now</h2></div>
            <form onSubmit={handleDonate} className="space-y-6">
              <div className="grid md:grid-cols-2 gap-6">
                <div className="space-y-2">
                  <label className="text-xs font-bold uppercase tracking-widest text-on-surface-variant block">Amount (₹)</label>
                  <div className="relative">
                    <span className="absolute left-4 top-1/2 -translate-y-1/2 font-bold">₹</span>
                    <input type="number" value={amount} onChange={e => setAmount(e.target.value)} placeholder="0"
                      className="w-full pl-8 pr-4 py-4 bg-surface-container-low border-none rounded-xl focus:ring-2 focus:ring-primary font-bold text-lg" />
                  </div>
                </div>
                <div className="space-y-2">
                  <label htmlFor="cause-select" className="text-xs font-bold uppercase tracking-widest text-on-surface-variant block">Cause</label>
                  <select id="cause-select" value={cause} onChange={e => setCause(e.target.value)} className="w-full px-4 py-4 bg-surface-container-low border-none rounded-xl focus:ring-2 focus:ring-primary appearance-none cursor-pointer">
                    <option>Education</option><option>Healthcare</option><option>Environment</option><option>Food Relief</option><option>Housing</option>
                  </select>
                </div>
              </div>
              {ngos.length > 0 && (
                <div className="space-y-2">
                  <label htmlFor="ngo-select" className="text-xs font-bold uppercase tracking-widest text-on-surface-variant block">Select NGO (optional)</label>
                  <select id="ngo-select" value={selNgo} onChange={e => setSelNgo(e.target.value)} className="w-full px-4 py-4 bg-surface-container-low border-none rounded-xl focus:ring-2 focus:ring-primary">
                    <option value="">General Pool</option>
                    {ngos.map(n => <option key={n.ngo_id} value={n.ngo_id}>{n.name} — {n.cause}</option>)}
                  </select>
                </div>
              )}
              <input value={impact} onChange={e => setImpact(e.target.value)} placeholder="Impact description (optional)"
                className="w-full px-4 py-4 bg-surface-container-low border-none rounded-xl focus:ring-2 focus:ring-primary" />
              <div className="p-6 bg-primary/5 rounded-xl flex items-center gap-4">
                <CreditCard className="text-primary flex-shrink-0" />
                <p className="text-sm text-on-surface-variant">Fiat payments only. No crypto required. Gateway is simulated.</p>
              </div>
              <button type="submit" disabled={loading}
                className="w-full bg-gradient-to-r from-primary to-primary-container text-white py-5 rounded-xl font-bold text-lg shadow-lg hover:translate-y-[-2px] transition-transform flex items-center justify-center gap-2 disabled:opacity-50">
                {loading ? <Loader2 className="w-5 h-5 animate-spin" /> : <CreditCard className="w-5 h-5" />}
                {paymentStage || 'Proceed to Payment'}
              </button>
            </form>
          </section>

          {/* Donation History */}
          {donations.length > 0 && (
            <motion.section initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="space-y-6">
              <h2 className="text-2xl font-bold">Your Donations ({donations.length})</h2>
              <div className="bg-white rounded-xl overflow-hidden border border-outline-variant/15">
                <table className="w-full text-left">
                  <thead className="bg-surface-container-low text-xs font-bold uppercase tracking-widest text-on-surface-variant">
                    <tr><th className="px-6 py-4">Block</th><th className="px-6 py-4">Amount</th><th className="px-6 py-4">Cause</th><th className="px-6 py-4">Status</th></tr>
                  </thead>
                  <tbody className="divide-y divide-outline-variant/10">
                    {donations.map((d, i) => (
                      <tr key={i} className="hover:bg-surface-container-low transition-colors">
                        <td className="px-6 py-4 font-mono text-xs text-primary">#{d.index}</td>
                        <td className="px-6 py-4 font-bold">₹{d.amount?.toLocaleString()}</td>
                        <td className="px-6 py-4 text-sm">{d.cause}</td>
                        <td className="px-6 py-4">
                          <span className={`flex items-center gap-2 text-xs font-bold px-3 py-1 rounded-full w-fit ${statusColor(d.status, d.flagged)}`}>
                            <span className={`w-1.5 h-1.5 rounded-full ${d.status === 'verified' ? 'bg-green-600' : d.status === 'utilized' ? 'bg-blue-600' : 'bg-amber-600'}`} />
                            {d.status}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </motion.section>
          )}
        </div>

        <div className="lg:col-span-5 space-y-12">
          {/* Track */}
          <section className="bg-slate-900 text-white p-8 rounded-xl shadow-xl relative overflow-hidden">
            <div className="relative z-10">
              <h2 className="text-2xl font-bold mb-4">Track Your Impact</h2>
              <p className="text-slate-400 text-sm mb-6">Verify your name and PIN to see your donation trail.</p>
              <div className="space-y-4">
                <input type="text" value={trackName} onChange={e => setTrackName(e.target.value)} placeholder={name || 'Donor name'}
                  className="w-full px-4 py-4 bg-white/10 border-none rounded-xl focus:ring-2 focus:ring-primary-container text-white placeholder:text-slate-500" />
                <input type="password" value={trackPin} onChange={e => setTrackPin(e.target.value)} placeholder={pin ? 'Use registered PIN or enter PIN' : 'PIN'}
                  className="w-full px-4 py-4 bg-white/10 border-none rounded-xl focus:ring-2 focus:ring-primary-container text-white placeholder:text-slate-500" />
                <button onClick={handleTrack} disabled={loading}
                  className="w-full bg-primary-container text-on-primary-container py-4 rounded-xl font-bold hover:bg-sky-400 transition-colors flex items-center justify-center gap-2 disabled:opacity-50">
                  {loading ? <Loader2 className="w-5 h-5 animate-spin" /> : <Search className="w-5 h-5" />}
                  Track Donations
                </button>
              </div>
            </div>
            <div className="absolute -bottom-10 -right-10 w-40 h-40 bg-primary opacity-20 blur-3xl" />
          </section>

          {/* Live Ledger — DYNAMIC, no fake data */}
          <section className="bg-surface-container p-8 rounded-xl border border-outline-variant/15">
            <div className="flex items-center justify-between mb-8">
              <div className="flex items-center gap-3"><Database className="text-primary" /><h2 className="text-xl font-bold">Live Ledger</h2></div>
              <div className="flex items-center gap-3">
                <span className="flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-widest text-green-600 bg-green-50 px-2 py-1 rounded">
                  <span className="w-1.5 h-1.5 bg-green-500 rounded-full animate-pulse" />Live
                </span>
                <button onClick={refreshLedger} title="Refresh" className="text-on-surface-variant hover:text-primary transition-colors">
                  <RefreshCw className="w-4 h-4" />
                </button>
              </div>
            </div>
            {liveLoading ? (
              <div className="flex justify-center py-8"><Loader2 className="w-6 h-6 text-primary animate-spin" /></div>
            ) : liveBlocks.length === 0 ? (
              <p className="text-center text-sm text-on-surface-variant py-8">No transactions yet. Be the first to donate!</p>
            ) : (
              <div className="space-y-4">
                {liveBlocks.map((block, i) => (
                  <motion.div key={block.index} initial={{ opacity: 0, x: -20 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: i * 0.1 }}
                    className={`flex items-center justify-between p-4 bg-white rounded-lg border-l-4 hover:shadow-md transition-all ${block.status === 'verified' ? 'border-green-500' : block.flagged ? 'border-red-500' : 'border-primary'}`}>
                    <div>
                      <p className="text-xs font-bold">Block #{block.index}</p>
                      <p className="text-[10px] text-on-surface-variant uppercase font-mono tracking-tighter">{block.cause} · ₹{block.amount?.toLocaleString()}</p>
                    </div>
                    <span className={`text-xs font-mono font-bold ${statusColor(block.status, block.flagged).split(' ')[0]}`}>
                      {block.status === 'verified' ? 'verified' : block.status === 'utilized' ? 'utilized' : block.flagged ? 'Flagged' : block.status}
                    </span>
                  </motion.div>
                ))}
              </div>
            )}
          </section>
        </div>
      </div>
    </motion.div>
  );
};

// ─── NGOScreen ────────────────────────────────────────────────────────────────
const NGOScreen: React.FC = () => {
  const [showRegister, setShowRegister] = useState(false);
  const [loggedIn, setLoggedIn] = useState(false);
  const [ngoName, setNgoName] = useState('');
  const [ngoPassword, setNgoPassword] = useState('');
  // Register form states
  const [regName, setRegName] = useState('');
  const [regCause, setRegCause] = useState('Education');
  const [regPassword, setRegPassword] = useState('');
  const [regEmail, setRegEmail] = useState('');
  const [regDescription, setRegDescription] = useState('');
  const [regLocation, setRegLocation] = useState('');
  const [blockIndex, setBlockIndex] = useState('');
  const [amountSpent, setAmountSpent] = useState('');
  const [description, setDescription] = useState('');
  const [beneficiaries, setBeneficiaries] = useState('');
  const [location, setLocation] = useState('');
  const [loading, setLoading] = useState(false);
  const [toast, setToast] = useState<ToastState | null>(null);
  const [dashboard, setDashboard] = useState<any>(null);
  // File upload state
  const [uploadStatus, setUploadStatus] = useState<'' | 'uploading' | 'success' | 'error'>('');
  const [uploadedHash, setUploadedHash] = useState('');
  const [uploadedFileName, setUploadedFileName] = useState('');
  const [uploadProgress, setUploadProgress] = useState(0);

  const loadDashboard = async () => {
    try {
      const dash = await apiService.get('/ngo/dashboard');
      if (dash.success) setDashboard(dash);
    } catch { }
  };

  const handleNgoRegister = async () => {
    if (!regName || !regCause || !regPassword) {
      setToast({ msg: 'Name, cause, and password required', type: 'error' });
      return;
    }
    setLoading(true);
    try {
      const res = await apiService.post('/ngo/register', {
        name: regName,
        cause: regCause,
        password: regPassword,
        email: regEmail,
        description: regDescription,
        location: regLocation,
      });
      if (res.success) {
        setToast({ msg: `NGO registered! ID: ${res.ngo_id}`, type: 'success' });
        setTimeout(() => {
          setShowRegister(false);
          setNgoName(regName);
          setNgoPassword(regPassword);
          handleNgoLogin();
        }, 1000);
      } else {
        setToast({ msg: res.error || 'Registration failed', type: 'error' });
      }
    } catch {
      setToast({ msg: 'Server error', type: 'error' });
    }
    setLoading(false);
  };

  const handleNgoLogin = async () => {
    if (!ngoName || !ngoPassword) { setToast({ msg: 'Name and password required', type: 'error' }); return; }
    setLoading(true);
    try {
      const res = await apiService.post('/ngo/login', { name: ngoName, password: ngoPassword });
      if (res.success) {
        setLoggedIn(true);
        setToast({ msg: `Welcome, ${res.name}!`, type: 'success' });
        await loadDashboard();
      } else setToast({ msg: res.error || 'Login failed', type: 'error' });
    } catch { setToast({ msg: 'Server error', type: 'error' }); }
    setLoading(false);
  };

  const handleSubmitProof = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!blockIndex || !amountSpent || !description) {
      setToast({ msg: 'Block index, amount spent, and description are required', type: 'error' }); return;
    }
    setLoading(true);
    try {
      const res = await apiService.post('/ngo/proof', {
        block_index: Number(blockIndex),
        amount_spent: Number(amountSpent),
        description,
        beneficiaries: Number(beneficiaries) || 0,
        location,
        // Include the uploaded file hash if available
        document_hash: uploadedHash || undefined,
      });
      if (res.success) {
        setToast({ msg: `Impact proof submitted for Block #${blockIndex}`, type: 'success' });
        setBlockIndex(''); setAmountSpent(''); setDescription('');
        setBeneficiaries(''); setLocation('');
        setUploadStatus(''); setUploadedHash(''); setUploadedFileName('');
        await loadDashboard();
      } else setToast({ msg: res.error || 'Submission failed', type: 'error' });
    } catch { setToast({ msg: 'Server error', type: 'error' }); }
    setLoading(false);
  };

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    if (file.size > 10 * 1024 * 1024) { setToast({ msg: 'File too large (max 10MB)', type: 'error' }); return; }
    setUploadStatus('uploading');
    setUploadProgress(0);
    // Simulate progress while uploading
    const progressInterval = setInterval(() => setUploadProgress(p => Math.min(p + 15, 85)), 200);
    try {
      const data = await apiService.uploadFile('/upload-pdf', file);
      clearInterval(progressInterval);
      setUploadProgress(100);
      if (data.success) {
        setUploadedHash(data.hash);
        setUploadedFileName(file.name);
        setUploadStatus('success');
        setToast({ msg: `File uploaded: ${file.name}`, type: 'success' });
      } else {
        setUploadStatus('error');
        setToast({ msg: data.error || 'Upload failed', type: 'error' });
      }
    } catch {
      clearInterval(progressInterval);
      setUploadStatus('error');
      setToast({ msg: 'Upload failed — server error', type: 'error' });
    }
  };

  const handleLogout = async () => {
    await apiService.post('/ngo/logout', {});
    setLoggedIn(false); setDashboard(null);
  };

  // Real proof statuses from dashboard blocks
  const recentBlocks: Block[] = (dashboard?.blocks || []).slice(0, 4);

  if (!loggedIn) {
    return (
      <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="max-w-lg mx-auto px-6 py-24 space-y-8">
        <AnimatePresence>{toast && <Toast msg={toast.msg} type={toast.type} onClose={() => setToast(null)} />}</AnimatePresence>
        
        {!showRegister ? (
          <>
            <div className="text-center space-y-4">
              <div className="w-20 h-20 bg-primary/10 rounded-full flex items-center justify-center mx-auto"><Landmark className="w-10 h-10 text-primary" /></div>
              <h1 className="text-4xl font-extrabold tracking-tighter">NGO Login</h1>
              <p className="text-on-surface-variant">Log in to your NGO account to submit impact proofs and manage your dashboard.</p>
            </div>
            <div className="bg-white p-8 rounded-2xl shadow-sm border border-outline-variant/15 space-y-4">
              <input value={ngoName} onChange={e => setNgoName(e.target.value)} placeholder="NGO Name" className="w-full px-4 py-4 bg-surface-container-low rounded-xl focus:ring-2 focus:ring-primary font-medium" />
              <input value={ngoPassword} onChange={e => setNgoPassword(e.target.value)} placeholder="Password" type="password"
                className="w-full px-4 py-4 bg-surface-container-low rounded-xl focus:ring-2 focus:ring-primary font-medium"
                onKeyDown={e => e.key === 'Enter' && handleNgoLogin()} />
              <button onClick={handleNgoLogin} disabled={loading}
                className="w-full bg-primary text-white py-4 rounded-xl font-bold text-lg hover:shadow-lg transition-all active:scale-[0.98] flex items-center justify-center gap-2 disabled:opacity-50">
                {loading ? <Loader2 className="w-5 h-5 animate-spin" /> : <LogIn className="w-5 h-5" />}
                Sign In
              </button>
              <p className="text-center text-xs text-on-surface-variant">Don't have an account?
                <button onClick={() => setShowRegister(true)} className="font-bold text-primary hover:underline ml-1">Register here</button>
              </p>
            </div>
          </>
        ) : (
          <>
            <div className="text-center space-y-4">
              <div className="w-20 h-20 bg-primary/10 rounded-full flex items-center justify-center mx-auto"><Landmark className="w-10 h-10 text-primary" /></div>
              <h1 className="text-4xl font-extrabold tracking-tighter">Register NGO</h1>
              <p className="text-on-surface-variant">Create your NGO account to start receiving verified donations.</p>
            </div>
            <div className="bg-white p-8 rounded-2xl shadow-sm border border-outline-variant/15 space-y-4">
              <input value={regName} onChange={e => setRegName(e.target.value)} placeholder="NGO Name" className="w-full px-4 py-4 bg-surface-container-low rounded-xl focus:ring-2 focus:ring-primary font-medium" />
              <select value={regCause} onChange={e => setRegCause(e.target.value)} className="w-full px-4 py-4 bg-surface-container-low rounded-xl focus:ring-2 focus:ring-primary appearance-none cursor-pointer">
                <option>Education</option><option>Healthcare</option><option>Environment</option><option>Food Relief</option><option>Housing</option><option>Other</option>
              </select>
              <input value={regPassword} onChange={e => setRegPassword(e.target.value)} placeholder="Password" type="password" className="w-full px-4 py-4 bg-surface-container-low rounded-xl focus:ring-2 focus:ring-primary font-medium" />
              <input value={regEmail} onChange={e => setRegEmail(e.target.value)} placeholder="Email" type="email" className="w-full px-4 py-4 bg-surface-container-low rounded-xl focus:ring-2 focus:ring-primary font-medium" />
              <textarea value={regDescription} onChange={e => setRegDescription(e.target.value)} placeholder="NGO Description (optional)" rows={3}
                className="w-full px-4 py-4 bg-surface-container-low rounded-xl focus:ring-2 focus:ring-primary font-medium resize-none" />
              <input value={regLocation} onChange={e => setRegLocation(e.target.value)} placeholder="Location (optional)" className="w-full px-4 py-4 bg-surface-container-low rounded-xl focus:ring-2 focus:ring-primary font-medium" />
              <button onClick={handleNgoRegister} disabled={loading}
                className="w-full bg-primary text-white py-4 rounded-xl font-bold text-lg hover:shadow-lg transition-all active:scale-[0.98] flex items-center justify-center gap-2 disabled:opacity-50">
                {loading ? <Loader2 className="w-5 h-5 animate-spin" /> : <Landmark className="w-5 h-5" />}
                Create NGO Account
              </button>
              <p className="text-center text-xs text-on-surface-variant">Already registered?
                <button onClick={() => setShowRegister(false)} className="font-bold text-primary hover:underline ml-1">Sign in instead</button>
              </p>
            </div>
          </>
        )}
      </motion.div>
    );
  }

  return (
    <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="max-w-7xl mx-auto px-6 py-12 space-y-12">
      <AnimatePresence>{toast && <Toast msg={toast.msg} type={toast.type} onClose={() => setToast(null)} />}</AnimatePresence>
      <header className="mb-12">
        <h1 className="text-4xl md:text-5xl font-extrabold tracking-tight mb-2">NGO Command Center</h1>
        <p className="text-on-surface-variant max-w-2xl text-lg">Manage your mission's transparency, verify impact milestones on-chain, and engage with your community of donors.</p>
      </header>

      <div className="grid md:grid-cols-12 gap-8">
        {/* Left Panel — real stats */}
        <div className="md:col-span-4 space-y-8">
          <section className="bg-surface-container-highest rounded-[16px] p-8 border-l-4 border-primary">
            <div className="flex items-center justify-between mb-4">
              <Verified className="text-primary w-8 h-8" />
              <span className="text-xs font-bold tracking-widest text-primary uppercase">Live Stats</span>
            </div>
            <div className="grid grid-cols-2 gap-4 mb-4">
              <div><p className="text-xs text-on-surface-variant">Total Raised</p><p className="text-2xl font-extrabold text-primary">₹{(dashboard?.stats?.total_raised ?? 0).toLocaleString()}</p></div>
              <div><p className="text-xs text-on-surface-variant">Beneficiaries</p><p className="text-2xl font-extrabold text-primary">{(dashboard?.stats?.beneficiaries ?? 0).toLocaleString()}</p></div>
              <div><p className="text-xs text-on-surface-variant">Pending</p><p className="text-xl font-bold text-amber-600">{dashboard?.stats?.pending_count ?? 0}</p></div>
              <div><p className="text-xs text-on-surface-variant">Verified</p><p className="text-xl font-bold text-green-600">{dashboard?.stats?.verified_count ?? 0}</p></div>
            </div>
          </section>

          <section className="bg-surface-container-low rounded-[16px] p-8">
            <h3 className="text-xl font-bold mb-6">Recent Donations</h3>
            <div className="space-y-6">
              {recentBlocks.length === 0 && <p className="text-sm text-on-surface-variant text-center py-4">No donations received yet.</p>}
              {recentBlocks.map((b, i) => (
                <div key={i} className="flex items-start justify-between">
                  <div>
                    <p className="font-mono text-xs text-on-surface-variant mb-1">{b.hash?.slice(0, 16)}...</p>
                    <p className="font-bold text-lg">₹{b.amount?.toLocaleString()}</p>
                    <p className="text-xs text-on-surface-variant">{b.cause}</p>
                  </div>
                  <div className="flex items-center gap-1.5 px-3 py-1 bg-white rounded-full border border-outline-variant/20">
                    <span className={`w-2 h-2 rounded-full ${b.status === 'verified' ? 'bg-green-500' : b.status === 'utilized' ? 'bg-blue-500' : 'bg-amber-500'}`} />
                    <span className="text-[10px] font-bold text-on-surface-variant uppercase tracking-tighter">{b.status}</span>
                  </div>
                </div>
              ))}
            </div>
            <button onClick={handleLogout}
              className="w-full mt-8 py-3 text-error font-bold text-sm hover:bg-surface-container transition-colors rounded-lg flex items-center justify-center gap-2">
              <LogOut className="w-4 h-4" /> Logout
            </button>
          </section>
        </div>

        {/* Impact Proof Form */}
        <div className="md:col-span-5">
          <section className="bg-white rounded-[16px] p-8 shadow-sm">
            <div className="flex items-center justify-between mb-8">
              <h3 className="text-2xl font-extrabold">Submit Impact Proof</h3>
              <div className="flex gap-1"><div className="h-1.5 w-6 bg-primary rounded-full" /><div className="h-1.5 w-6 bg-surface-variant rounded-full" /><div className="h-1.5 w-6 bg-surface-variant rounded-full" /></div>
            </div>
            <form onSubmit={handleSubmitProof} className="space-y-6">
              <div className="grid md:grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs font-bold uppercase tracking-widest text-on-surface-variant mb-2">Block Index #</label>
                  <input type="number" value={blockIndex} onChange={e => setBlockIndex(e.target.value)} placeholder="e.g. 3" className="w-full bg-surface-container-low border-none rounded-xl focus:ring-2 focus:ring-primary p-4" />
                </div>
                <div>
                  <label className="block text-xs font-bold uppercase tracking-widest text-on-surface-variant mb-2">Amount Spent (₹)</label>
                  <input type="number" value={amountSpent} onChange={e => setAmountSpent(e.target.value)} placeholder="0" className="w-full bg-surface-container-low border-none rounded-xl focus:ring-2 focus:ring-primary p-4" />
                </div>
              </div>
              <div>
                <label className="block text-xs font-bold uppercase tracking-widest text-on-surface-variant mb-2">Impact Description</label>
                <textarea value={description} onChange={e => setDescription(e.target.value)} rows={4}
                  placeholder="Describe the specific outcome of this milestone..." className="w-full bg-surface-container-low border-none rounded-xl focus:ring-2 focus:ring-primary p-4 resize-none" />
              </div>
              <div className="grid md:grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs font-bold uppercase tracking-widest text-on-surface-variant mb-2">Beneficiaries</label>
                  <input type="number" value={beneficiaries} onChange={e => setBeneficiaries(e.target.value)} placeholder="0" className="w-full bg-surface-container-low border-none rounded-xl focus:ring-2 focus:ring-primary p-4" />
                </div>
                <div>
                  <label className="block text-xs font-bold uppercase tracking-widest text-on-surface-variant mb-2">Location</label>
                  <input type="text" value={location} onChange={e => setLocation(e.target.value)} placeholder="e.g. Mumbai, India" className="w-full bg-surface-container-low border-none rounded-xl focus:ring-2 focus:ring-primary p-4" />
                </div>
              </div>

              {/* File Upload — fully functional */}
              <div>
                <label className="block text-xs font-bold uppercase tracking-widest text-on-surface-variant mb-2">Upload Evidence (PDF/JPG/PNG)</label>
                <div className={`border-2 border-dashed rounded-xl p-8 text-center transition-colors cursor-pointer group relative ${uploadStatus === 'success' ? 'border-green-400 bg-green-50/50' : uploadStatus === 'error' ? 'border-red-400 bg-red-50/50' : 'border-outline-variant hover:bg-surface-container-low bg-surface-container-low/50'}`}>
                  <input type="file" accept=".pdf,.jpg,.jpeg,.png,.doc,.docx"
                    title="Upload Evidence (PDF/JPG/PNG)"
                    className="absolute inset-0 w-full h-full opacity-0 cursor-pointer z-10"
                    onChange={handleFileChange}
                    disabled={uploadStatus === 'uploading'} />
                  {uploadStatus === 'uploading' ? (
                    <>
                      <Loader2 className="w-10 h-10 text-primary mx-auto mb-2 animate-spin" />
                      <p className="text-sm text-primary font-bold">Uploading...</p>
                      <div className="mt-3 h-2 bg-surface-container rounded-full overflow-hidden mx-auto max-w-xs">
                        <motion.div className="h-full bg-primary rounded-full" animate={{ width: `${uploadProgress}%` }} transition={{ duration: 0.2 }} />
                      </div>
                    </>
                  ) : uploadStatus === 'success' ? (
                    <>
                      <CheckCircle2 className="w-10 h-10 text-green-500 mx-auto mb-2" />
                      <p className="text-sm font-bold text-green-700">Uploaded: {uploadedFileName}</p>
                      <p className="text-[10px] text-green-600 font-mono mt-1 break-all">Hash: {uploadedHash.slice(0, 32)}...</p>
                      <p className="text-[10px] text-green-600 mt-1">Click to replace</p>
                    </>
                  ) : uploadStatus === 'error' ? (
                    <>
                      <XCircle className="w-10 h-10 text-red-500 mx-auto mb-2" />
                      <p className="text-sm text-red-600 font-bold">Upload failed — click to retry</p>
                    </>
                  ) : (
                    <>
                      <CloudUpload className="w-10 h-10 text-outline-variant mx-auto mb-2 group-hover:text-primary transition-colors" />
                      <p className="text-sm text-on-surface-variant">Drag & drop or <span className="text-primary font-bold">browse</span></p>
                      <p className="text-[10px] text-outline-variant mt-1 italic">Max 25MB · PDF, JPG, PNG, DOC</p>
                    </>
                  )}
                </div>
              </div>

              <button type="submit" disabled={loading}
                className="w-full bg-primary text-white py-4 rounded-xl font-bold text-lg shadow-lg hover:shadow-primary/20 transition-all active:scale-[0.98] flex items-center justify-center gap-2 disabled:opacity-50">
                {loading ? <Loader2 className="w-5 h-5 animate-spin" /> : <Send className="w-5 h-5" />}
                {loading ? 'Submitting...' : 'Submit Impact Proof'}
              </button>
            </form>
          </section>
        </div>

        {/* Proof Status — DYNAMIC from real dashboard blocks */}
        <div className="md:col-span-3">
          <section className="bg-surface-container-low rounded-[16px] p-8 h-full">
            <div className="flex items-center justify-between mb-8">
              <h3 className="text-xl font-bold">Proof Status</h3>
              <button onClick={loadDashboard} title="Refresh" className="text-on-surface-variant hover:text-primary"><RefreshCw className="w-4 h-4" /></button>
            </div>
            {recentBlocks.length === 0 ? (
              <p className="text-sm text-on-surface-variant text-center py-8">No proofs submitted yet.</p>
            ) : (
              <div className="relative space-y-10">
                <div className="absolute left-[11px] top-2 bottom-2 w-0.5 bg-outline-variant/30" />
                {recentBlocks.map((b, i) => {
                  const isVerified = b.status === 'verified';
                  const isUtilized = b.status === 'utilized';
                  const isFlagged = b.flagged;
                  const dotColor = isVerified ? 'bg-green-500' : isFlagged ? 'bg-error' : isUtilized ? 'bg-blue-500' : 'bg-amber-500';
                  const label = isVerified ? 'Verified' : isFlagged ? 'Flagged' : isUtilized ? 'Proof Submitted' : 'Pending';
                  const labelColor = isVerified ? 'text-green-600' : isFlagged ? 'text-error' : isUtilized ? 'text-blue-600' : 'text-amber-600';
                  const Icon = isVerified ? CheckCircle2 : isFlagged ? XCircle : isUtilized ? Clock : MoreHorizontal;
                  return (
                    <div key={i} className="relative flex gap-4">
                      <div className={`z-10 ${dotColor} rounded-full h-6 w-6 flex items-center justify-center border-4 border-surface-container-low`}>
                        <Icon className="w-3 h-3 text-white" />
                      </div>
                      <div>
                        <p className={`text-xs font-bold uppercase tracking-tighter ${labelColor}`}>{label}</p>
                        <h4 className="font-bold text-sm">Block #{b.index} · {b.cause}</h4>
                        <p className="text-[11px] text-on-surface-variant mt-1">₹{b.amount?.toLocaleString()} {b.ngo_name ? `→ ${b.ngo_name}` : ''}</p>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </section>
        </div>
      </div>
    </motion.div>
  );
};

// ─── AuditorScreen ────────────────────────────────────────────────────────────
const AuditorScreen: React.FC = () => {
  const [loggedIn, setLoggedIn] = useState(false);
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [toast, setToast] = useState<ToastState | null>(null);
  const [dashboard, setDashboard] = useState<any>(null);
  const [chainValid, setChainValid] = useState<boolean | null>(null);
  const [investigateIdx, setInvestigateIdx] = useState<number | null>(null);
  const [showAllTasks, setShowAllTasks] = useState(false);

  const fetchDashboard = useCallback(async () => {
    try {
      const res = await apiService.get('/auditor/dashboard');
      if (res.success) setDashboard(res);
    } catch { }
  }, []);

  useEffect(() => { if (loggedIn) fetchDashboard(); }, [loggedIn, fetchDashboard]);

  const handleLogin = async () => {
    if (!username || !password) { setToast({ msg: 'Enter username & password', type: 'error' }); return; }
    setLoading(true);
    try {
      const res = await apiService.post('/auditor/login', { username, password });
      if (res.success) { setLoggedIn(true); setToast({ msg: 'Auditor access granted', type: 'success' }); }
      else setToast({ msg: res.error || 'Login failed', type: 'error' });
    } catch { setToast({ msg: 'Server error', type: 'error' }); }
    setLoading(false);
  };

  const handleLogout = async () => {
    await apiService.post('/auditor/logout', {});
    setLoggedIn(false); setDashboard(null); setUsername(''); setPassword('');
  };

  const handleVerify = async (blockIndex: number) => {
    setLoading(true);
    try {
      const res = await apiService.post('/auditor/verify', { block_index: blockIndex, decision: 'verify' });
      if (res.success) { setToast({ msg: `Block #${blockIndex} verified ✓`, type: 'success' }); fetchDashboard(); }
      else setToast({ msg: res.error || 'Verify failed', type: 'error' });
    } catch { setToast({ msg: 'Server error', type: 'error' }); }
    setLoading(false);
  };

  const handleFlag = async (blockIndex: number) => {
    setLoading(true);
    try {
      const res = await apiService.post('/auditor/verify', { block_index: blockIndex, decision: 'reject', notes: 'Rejected by auditor' });
      if (res.success) { setToast({ msg: `Block #${blockIndex} rejected`, type: 'success' }); fetchDashboard(); }
      else setToast({ msg: res.error || 'Reject failed', type: 'error' });
    } catch { setToast({ msg: 'Server error', type: 'error' }); }
    setLoading(false);
  };

  const handleVerifyChain = async () => {
    try {
      const res = await apiService.get('/chain');
      setChainValid(res.valid);
      setToast({ msg: res.valid ? `Chain valid ✓ (${res.length} blocks)` : `Chain INVALID: ${res.message}`, type: res.valid ? 'success' : 'error' });
    } catch { setToast({ msg: 'Server error', type: 'error' }); }
  };

  const pendingBlocks = dashboard?.pending_review || [];
  const flaggedBlocks = dashboard?.flagged || [];
  const allBlocks = dashboard?.all_blocks || [];
  const displayBlocks = showAllTasks ? allBlocks : pendingBlocks.slice(0, 6);

  if (!loggedIn) {
    return (
      <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="max-w-lg mx-auto px-6 py-24 space-y-8">
        <AnimatePresence>{toast && <Toast msg={toast.msg} type={toast.type} onClose={() => setToast(null)} />}</AnimatePresence>
        <div className="text-center space-y-4">
          <div className="w-20 h-20 bg-primary/10 rounded-full flex items-center justify-center mx-auto"><Shield className="w-10 h-10 text-primary" /></div>
          <h1 className="text-4xl font-extrabold tracking-tighter">Auditor Login</h1>
          <p className="text-on-surface-variant">Enter your auditor credentials (set via AUDITOR_USER / AUDITOR_PASS in .env).</p>
        </div>
        <div className="bg-white p-8 rounded-2xl shadow-sm border border-outline-variant/15 space-y-4">
          <input value={username} onChange={e => setUsername(e.target.value)} placeholder="Username" className="w-full px-4 py-4 bg-surface-container-low rounded-xl focus:ring-2 focus:ring-primary font-medium" />
          <input value={password} onChange={e => setPassword(e.target.value)} placeholder="Password" type="password"
            className="w-full px-4 py-4 bg-surface-container-low rounded-xl focus:ring-2 focus:ring-primary font-medium"
            onKeyDown={e => e.key === 'Enter' && handleLogin()} />
          <button onClick={handleLogin} disabled={loading}
            className="w-full bg-primary text-white py-4 rounded-xl font-bold text-lg hover:shadow-lg transition-all active:scale-[0.98] flex items-center justify-center gap-2 disabled:opacity-50">
            {loading ? <Loader2 className="w-5 h-5 animate-spin" /> : <LogIn className="w-5 h-5" />}
            Sign In
          </button>
        </div>
      </motion.div>
    );
  }

  return (
    <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="max-w-7xl mx-auto px-6 py-12 space-y-16">
      <AnimatePresence>{toast && <Toast msg={toast.msg} type={toast.type} onClose={() => setToast(null)} />}</AnimatePresence>

      <section className="grid lg:grid-cols-12 gap-12 items-end">
        <div className="lg:col-span-8">
          <h1 className="text-5xl lg:text-7xl font-extrabold tracking-tighter leading-none mb-6">
            Auditor <br /><span className="text-primary-container">Control Center</span>
          </h1>
          <p className="text-xl text-on-surface-variant max-w-2xl leading-relaxed">Monitor chain integrity and verify impact proofs.</p>
          <button onClick={handleLogout} className="mt-4 flex items-center gap-2 text-sm text-error font-bold hover:underline">
            <LogOut className="w-4 h-4" /> Logout
          </button>
        </div>
        <div className="lg:col-span-4">
          <div className="p-8 rounded-[32px] bg-slate-900 text-white w-full flex flex-col gap-6 relative overflow-hidden">
            <Shield className="absolute top-0 right-0 p-4 w-32 h-32 opacity-10" />
            <div>
              <p className="text-xs uppercase tracking-widest opacity-60 mb-1">Chain Status</p>
              <h3 className="text-3xl font-bold">{dashboard ? `${dashboard.total_blocks} Blocks` : 'Loading...'}</h3>
            </div>
            <div className="flex items-center gap-4">
              <div className={`h-12 w-12 rounded-full flex items-center justify-center ${dashboard?.chain_valid ? 'bg-green-500' : 'bg-amber-500'}`}>
                <Shield className="text-white w-6 h-6" />
              </div>
              <div>
                <p className="text-2xl font-bold">{dashboard?.chain_valid ? 'Valid' : 'Checking...'}</p>
                <p className="text-xs text-primary-fixed-dim">Chain Integrity</p>
              </div>
            </div>
            <div className="pt-4 border-t border-white/10">
              <p className="text-xs opacity-60">Pending: {pendingBlocks.length} | Flagged: {flaggedBlocks.length}</p>
            </div>
          </div>
        </div>
      </section>

      <div className="grid lg:grid-cols-12 gap-6">
        <div className="lg:col-span-8 bg-surface-container-low rounded-[24px] p-8">
          <div className="flex justify-between items-center mb-10">
            <div className="flex items-center gap-3"><Activity className="text-primary w-8 h-8" /><h2 className="text-2xl font-bold">Flagged Blocks</h2></div>
            <span className="px-3 py-1 rounded-full bg-error-container text-on-error-container text-xs font-bold uppercase tracking-tight">
              {flaggedBlocks.length} Alert{flaggedBlocks.length !== 1 ? 's' : ''}
            </span>
          </div>
          <div className="space-y-4">
            {flaggedBlocks.length === 0 && <p className="text-on-surface-variant text-center py-8">No flagged blocks. Chain is clean ✓</p>}
            {flaggedBlocks.map((block: Block, i: number) => (
              <div key={i} className="flex flex-col md:flex-row md:items-center justify-between p-6 bg-white rounded-xl hover:shadow-md transition-all">
                <div className="flex items-center gap-6 mb-4 md:mb-0">
                  <div className="p-3 bg-error-container rounded-lg"><AlertTriangle className="text-on-error-container" /></div>
                  <div>
                    <h4 className="font-bold">Block #{block.index} — ₹{block.amount?.toLocaleString()}</h4>
                    <p className="text-sm text-on-surface-variant">{block.flag_reason || 'Flagged'} • {block.cause}</p>
                  </div>
                </div>
                <div className="flex items-center gap-4">
                  <span className="text-sm font-bold text-error">Flagged</span>
                  <button onClick={() => setInvestigateIdx(investigateIdx === block.index ? null : block.index)}
                    className="px-4 py-2 text-sm font-bold text-primary hover:bg-surface-container-high rounded-lg transition-colors">
                    {investigateIdx === block.index ? 'Close' : 'Investigate'}
                  </button>
                </div>
              </div>
            ))}
            {flaggedBlocks.map((block: Block) => investigateIdx === block.index && (
              <motion.div key={`detail-${block.index}`} initial={{ opacity: 0, y: -10 }} animate={{ opacity: 1, y: 0 }}
                className="p-6 bg-slate-900 text-white rounded-xl space-y-3">
                <h4 className="font-bold text-lg">Block #{block.index} Details</h4>
                <div className="grid md:grid-cols-2 gap-4 text-sm">
                  <div><span className="opacity-50">Donor:</span> <span className="font-mono">{block.donor}</span></div>
                  <div><span className="opacity-50">Amount:</span> ₹{block.amount?.toLocaleString()}</div>
                  <div><span className="opacity-50">Cause:</span> {block.cause}</div>
                  <div><span className="opacity-50">Status:</span> {block.status}</div>
                  <div><span className="opacity-50">Hash:</span> <span className="font-mono text-xs">{block.hash?.slice(0, 20)}...</span></div>
                  <div><span className="opacity-50">Reason:</span> {block.flag_reason}</div>
                </div>
                <div className="flex gap-3 pt-2">
                  <button onClick={() => handleVerify(block.index)} disabled={loading}
                    className="px-6 py-2 bg-green-600 text-white rounded-lg font-bold text-sm hover:bg-green-500 disabled:opacity-50">
                    Mark Valid ✓
                  </button>
                </div>
              </motion.div>
            ))}
          </div>
        </div>

        <div className="lg:col-span-4 flex flex-col gap-6">
          <div className="bg-surface-container rounded-[24px] p-8 flex-1">
            <h3 className="text-xl font-bold mb-8">Stats</h3>
            <div className="space-y-6">
              <div className="flex justify-between"><span className="text-on-surface-variant text-sm">Total Blocks</span><span className="font-bold">{dashboard?.total_blocks ?? '—'}</span></div>
              <div className="flex justify-between"><span className="text-on-surface-variant text-sm">Pending Review</span><span className="font-bold text-amber-600">{pendingBlocks.length}</span></div>
              <div className="flex justify-between"><span className="text-on-surface-variant text-sm">Flagged</span><span className="font-bold text-error">{flaggedBlocks.length}</span></div>
              <div className="flex justify-between"><span className="text-on-surface-variant text-sm">Total Donated</span><span className="font-bold">₹{(dashboard?.stats?.total_amount ?? 0).toLocaleString()}</span></div>
            </div>
          </div>
          <button onClick={handleVerifyChain}
            className="bg-primary text-white rounded-[24px] p-8 flex items-center justify-between group cursor-pointer hover:bg-primary-container transition-colors duration-300">
            <div>
              <h4 className="font-bold text-xl mb-1">Verify Chain</h4>
              <p className="text-xs opacity-70">{chainValid === null ? 'Click to verify' : chainValid ? '✓ Chain Valid' : '✗ Chain Invalid!'}</p>
            </div>
            <Verified className="w-10 h-10 group-hover:scale-110 transition-transform" />
          </button>
        </div>
      </div>

      <section>
        <div className="flex justify-between items-center mb-8">
          <h2 className="text-3xl font-bold">
            {showAllTasks ? 'All Donation Blocks' : 'Pending Impact Verification'}
            <span className="text-lg font-normal text-on-surface-variant ml-3">({displayBlocks.length})</span>
          </h2>
          <button onClick={() => setShowAllTasks(!showAllTasks)} className="text-primary font-bold flex items-center gap-2 hover:underline">
            {showAllTasks ? 'Show Pending Only' : 'View All Tasks'} <ArrowRight className="w-4 h-4" />
          </button>
        </div>
        {displayBlocks.length === 0 && (
          <div className="text-center py-16 text-on-surface-variant">
            <CheckCircle2 className="w-16 h-16 mx-auto mb-4 text-green-500" />
            <p className="text-xl font-bold">No pending verifications</p>
            <p className="text-sm">All impact proofs have been reviewed.</p>
          </div>
        )}
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-8">
          {displayBlocks.map((block: Block, i: number) => (
            <motion.div key={block.index ?? i} initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.05 }}
              className="bg-white rounded-[24px] overflow-hidden group shadow-sm border border-outline-variant/10">
              <div className="p-2 bg-surface-container-low">
                <div className="flex items-center justify-between px-4 py-2">
                  <span className="text-[10px] font-bold uppercase tracking-wider">Block #{block.index}</span>
                  <span className={`text-[10px] font-bold uppercase px-2 py-0.5 rounded-full ${block.status === 'verified' ? 'bg-green-50 text-green-600' : block.status === 'utilized' ? 'bg-blue-50 text-blue-600' : block.flagged ? 'bg-red-50 text-red-600' : 'bg-amber-50 text-amber-600'}`}>
                    {block.status === 'verified' ? 'verified' : block.status === 'utilized' ? 'utilized' : block.flagged ? 'Flagged' : block.status}
                  </span>
                </div>
              </div>
              <div className="p-6">
                <h3 className="font-bold text-lg mb-1">{block.cause || 'Donation'}</h3>
                <p className="text-sm text-on-surface-variant mb-1">₹{block.amount?.toLocaleString()} from <span className="font-mono text-xs">{block.donor?.slice(0, 12)}...</span></p>
                {block.ngo_name && <p className="text-xs text-primary mb-2">→ {block.ngo_name}</p>}
                {block.proof && <p className="text-xs text-on-surface-variant mb-2 line-clamp-2">Proof: {block.proof.description}</p>}
                <div className="flex gap-3 mt-4">
                  {block.status !== 'verified' && (
                    <>
                      <button onClick={() => handleFlag(block.index)} disabled={loading}
                        className="flex-1 py-3 bg-surface-container-high hover:bg-error/10 hover:text-error font-bold rounded-xl transition-all disabled:opacity-50 text-sm">Reject</button>
                      <button onClick={() => handleVerify(block.index)} disabled={loading}
                        className="flex-1 py-3 bg-primary text-white hover:bg-primary-container font-bold rounded-xl shadow-lg shadow-primary/20 transition-all disabled:opacity-50 text-sm">Approve</button>
                    </>
                  )}
                  {block.status === 'verified' && (
                    <div className="w-full py-3 text-center text-green-600 font-bold text-sm flex items-center justify-center gap-2">
                      <CheckCircle2 className="w-4 h-4" /> Verified
                    </div>
                  )}
                </div>
              </div>
            </motion.div>
          ))}
        </div>
      </section>
    </motion.div>
  );
};

// ─── ExplorerScreen ───────────────────────────────────────────────────────────
const ExplorerScreen: React.FC = () => {
  const [chain, setChain] = useState<Block[]>([]);
  const [chainValid, setChainValid] = useState(true);
  const [showAll, setShowAll] = useState(false);
  const [selectedBlock, setSelectedBlock] = useState<Block | null>(null);
  const [stats, setStats] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [fetchError, setFetchError] = useState(false);

  useEffect(() => {
    setFetchError(false);
    Promise.all([
      apiService.get('/chain'),
      apiService.get('/stats'),
    ]).then(([chainRes, statsRes]) => {
      if (chainRes.success) { setChain(chainRes.chain || []); setChainValid(chainRes.valid); }
      else setFetchError(true);
      if (statsRes.success || statsRes.total_donations !== undefined) setStats(statsRes);
    }).catch(() => setFetchError(true)).finally(() => setLoading(false));
  }, []);

  const blocks = chain.filter(b => b.index > 0 && b.donor !== 'SYSTEM' && b.donor !== 'IMPACT_PROOF').reverse();
  const displayBlocks = showAll ? blocks : blocks.slice(0, 8);
  const detail = selectedBlock || (displayBlocks.length > 0 ? displayBlocks[0] : null);

  return (
    <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="max-w-7xl mx-auto px-6 py-12 space-y-12">
      <header className="flex flex-col md:flex-row justify-between items-end gap-6">
        <div>
          <h1 className="text-4xl font-extrabold tracking-tight mb-2">Network Explorer</h1>
          <p className="text-on-surface-variant">Real-time blockchain ledger for the ClearGive protocol.</p>
        </div>
        <div className="px-4 py-2 bg-surface-container rounded-lg border border-outline-variant/10 flex items-center gap-2">
          {loading ? <Loader2 className="w-4 h-4 animate-spin text-primary" /> : <div className={`w-2 h-2 rounded-full animate-pulse ${chainValid ? 'bg-green-500' : 'bg-red-500'}`} />}
          <span className="text-xs font-bold font-mono">{loading ? 'Loading...' : chainValid ? 'Chain Valid' : 'Chain Invalid!'}</span>
        </div>
      </header>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-6">
        {[
          { label: 'Total Blocks', value: chain.length.toString(), icon: <Layers className="w-4 h-4" /> },
          { label: 'Chain Valid', value: loading ? '...' : chainValid ? '✓ Yes' : '✗ No', icon: <Shield className="w-4 h-4" /> },
          { label: 'Total Donated', value: `₹${(stats?.total_amount ?? 0).toLocaleString()}`, icon: <Heart className="w-4 h-4" /> },
          { label: 'Unique Donors', value: (stats?.unique_donors ?? 0).toString(), icon: <Globe className="w-4 h-4" /> },
        ].map((stat, i) => (
          <div key={i} className="bg-white p-6 rounded-2xl border border-outline-variant/10 shadow-sm">
            <div className="text-primary mb-3">{stat.icon}</div>
            <p className="text-2xl font-extrabold mb-1">{stat.value}</p>
            <p className="text-[10px] font-bold uppercase tracking-widest text-on-surface-variant">{stat.label}</p>
          </div>
        ))}
      </div>

      <div className="grid lg:grid-cols-12 gap-8">
        <div className="lg:col-span-8 space-y-8">
          <section className="bg-white rounded-2xl border border-outline-variant/10 overflow-hidden shadow-sm">
            <div className="p-6 border-b border-outline-variant/10 flex justify-between items-center">
              <h3 className="font-bold text-lg">{showAll ? 'All Blocks' : 'Recent Blocks'} ({displayBlocks.length})</h3>
              <button onClick={() => setShowAll(!showAll)} className="text-xs font-bold text-primary hover:underline">
                {showAll ? 'Show Recent' : 'View All'}
              </button>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left">
                <thead className="bg-surface-container-low text-[10px] font-bold uppercase tracking-widest text-on-surface-variant">
                  <tr><th className="px-6 py-4">Block</th><th className="px-6 py-4">Hash</th><th className="px-6 py-4">Donor</th><th className="px-6 py-4">Amount</th><th className="px-6 py-4">Status</th></tr>
                </thead>
                <tbody className="divide-y divide-outline-variant/10 text-sm">
                  {loading && <tr><td colSpan={5} className="px-6 py-8 text-center"><Loader2 className="w-6 h-6 text-primary animate-spin mx-auto" /></td></tr>}
                  {!loading && displayBlocks.length === 0 && <tr><td colSpan={5} className="px-6 py-8 text-center text-on-surface-variant">No blocks yet. Make a donation first!</td></tr>}
                  {displayBlocks.map((b, i) => (
                    <tr key={i} onClick={() => setSelectedBlock(b)}
                      className={`hover:bg-surface-container-low transition-colors cursor-pointer ${selectedBlock?.index === b.index ? 'bg-primary/5' : ''}`}>
                      <td className="px-6 py-4 font-bold text-primary">#{b.index}</td>
                      <td className="px-6 py-4 font-mono text-xs">{b.hash?.slice(0, 12)}...</td>
                      <td className="px-6 py-4 font-mono text-xs">{b.donor?.slice(0, 10)}...</td>
                      <td className="px-6 py-4 font-bold">₹{b.amount?.toLocaleString()}</td>
                      <td className="px-6 py-4">
                        <span className={`text-xs font-bold px-2 py-1 rounded-full ${b.status === 'verified' ? 'bg-green-50 text-green-600' : b.status === 'utilized' ? 'bg-blue-50 text-blue-600' : b.flagged ? 'bg-red-50 text-red-600' : 'bg-amber-50 text-amber-600'}`}>
                          {b.status === 'verified' ? 'verified' : b.status === 'utilized' ? 'utilized' : b.flagged ? 'Flagged' : b.status}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          {detail && (
            <motion.section key={detail.index} initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }}
              className="bg-slate-900 text-white p-8 rounded-2xl relative overflow-hidden">
              <div className="relative z-10">
                <h3 className="text-2xl font-bold mb-6">Block Detail: #{detail.index}</h3>
                <div className="grid md:grid-cols-2 gap-8">
                  <div className="space-y-4">
                    <div><p className="text-[10px] font-bold uppercase tracking-widest opacity-50 mb-1">Block Hash</p><p className="font-mono text-sm break-all">{detail.hash}</p></div>
                    <div><p className="text-[10px] font-bold uppercase tracking-widest opacity-50 mb-1">Timestamp</p><p className="text-sm">{detail.timestamp}</p></div>
                    <div><p className="text-[10px] font-bold uppercase tracking-widest opacity-50 mb-1">Cause</p><p className="text-sm">{detail.cause || '—'}</p></div>
                  </div>
                  <div className="space-y-4">
                    <div><p className="text-[10px] font-bold uppercase tracking-widest opacity-50 mb-1">Donor</p><p className="font-mono text-sm">{detail.donor}</p></div>
                    <div><p className="text-[10px] font-bold uppercase tracking-widest opacity-50 mb-1">Amount</p><p className="text-sm font-bold">₹{detail.amount?.toLocaleString()}</p></div>
                    <div>
                      <p className="text-[10px] font-bold uppercase tracking-widest opacity-50 mb-1">Status</p>
                      <div className="flex items-center gap-2">
                        <div className={`w-2 h-2 rounded-full ${detail.status === 'verified' ? 'bg-green-500' : detail.status === 'utilized' ? 'bg-blue-500' : detail.flagged ? 'bg-red-500' : 'bg-amber-500'}`} />
                        <p className="text-sm font-bold">{detail.status} {detail.flagged && detail.status !== 'verified' && detail.status !== 'utilized' ? '(Flagged)' : ''}</p>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
              <div className="absolute top-0 right-0 p-8 opacity-5"><Database className="w-48 h-48" /></div>
            </motion.section>
          )}
        </div>

        <div className="lg:col-span-4 space-y-8">
          <section className="bg-surface-container-low p-8 rounded-2xl border border-outline-variant/10">
            <h3 className="text-xl font-bold mb-8">Verification Protocol</h3>
            <div className="space-y-8 relative">
              <div className="absolute left-[15px] top-2 bottom-2 w-0.5 bg-primary/20" />
              {(() => {
                const hasBlocks = chain.length > 1;
                const hasRealDonations = blocks.length > 0;
                const isValid = chainValid && !fetchError;
                const protocolSteps = [
                  { title: 'Transaction Broadcast', desc: 'NGO submits impact proof to the network.', status: hasBlocks ? 'complete' : loading ? 'active' : 'pending' },
                  { title: 'Node Validation', desc: 'Nodes verify metadata and GPS integrity.', status: hasRealDonations ? 'complete' : hasBlocks ? 'active' : 'pending' },
                  { title: 'Consensus Reached', desc: '90%+ of nodes agree on validity.', status: isValid && hasRealDonations ? 'complete' : hasRealDonations ? 'active' : 'pending' },
                  { title: 'Block Anchoring', desc: 'Event permanently etched onto the ledger.', status: isValid && hasRealDonations ? 'complete' : 'pending' },
                ];
                return protocolSteps.map((step, i) => (
                  <div key={i} className="relative flex gap-6">
                    <div className={`z-10 w-8 h-8 rounded-full flex items-center justify-center border-4 border-surface-container-low ${step.status === 'complete' ? 'bg-green-500' : step.status === 'active' ? 'bg-primary animate-pulse' : 'bg-outline-variant'}`}>
                      {step.status === 'complete' ? <CheckCircle2 className="w-3 h-3 text-white" /> : <div className="w-1.5 h-1.5 bg-white rounded-full" />}
                    </div>
                    <div>
                      <h4 className={`font-bold text-sm ${step.status === 'pending' ? 'opacity-40' : ''}`}>{step.title}</h4>
                      <p className={`text-[11px] mt-1 leading-relaxed ${step.status === 'pending' ? 'opacity-40' : 'text-on-surface-variant'}`}>{step.desc}</p>
                    </div>
                  </div>
                ));
              })()}
            </div>
          </section>

          <section className="bg-white p-8 rounded-2xl border border-outline-variant/10 shadow-sm">
            <div className="flex items-center gap-3 mb-6"><BarChart3 className="text-primary" /><h3 className="font-bold">Network Health</h3></div>
            <div className="space-y-4">
              <div className="flex justify-between text-xs"><span className="text-on-surface-variant">Chain Integrity</span><span className="font-bold">{loading ? '...' : chainValid ? '✓ Valid' : '✗ Invalid'}</span></div>
              <div className="h-1.5 w-full bg-surface-container rounded-full overflow-hidden">
                <div className={`h-full ${chainValid ? 'bg-green-500' : 'bg-red-500'} w-full`} />
              </div>
              <div className="flex justify-between text-xs"><span className="text-on-surface-variant">Total Blocks</span><span className="font-bold">{chain.length}</span></div>
              <div className="flex justify-between text-xs"><span className="text-on-surface-variant">Genuine Donations</span><span className="font-bold">{blocks.length}</span></div>
            </div>
          </section>
        </div>
      </div>
    </motion.div>
  );
};

// ─── DatasetScreen (Analytics) ────────────────────────────────────────────────
const DatasetScreen: React.FC = () => {
  const [stats, setStats] = useState<any>(null);
  const [ngos, setNgos] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [ngosLoading, setNgosLoading] = useState(false);
  const [query, setQuery] = useState('');
  const [sectorFilter, setSectorFilter] = useState('All');
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [totalNgos, setTotalNgos] = useState(0);

  useEffect(() => {
    apiService.get('/dataset/stats')
      .then(res => { if (res.success) setStats(res); })
      .catch(() => { })
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    setNgosLoading(true);
    apiService.get(`/dataset/ngos?q=${encodeURIComponent(query)}&sector=${encodeURIComponent(sectorFilter === 'All' ? '' : sectorFilter)}&page=${page}&per_page=15`)
      .then(res => {
        if (res.success) { setNgos(res.ngos || []); setTotalPages(res.total_pages || 1); setTotalNgos(res.total || 0); }
      })
      .catch(() => { })
      .finally(() => setNgosLoading(false));
  }, [query, sectorFilter, page]);

  if (loading) return (
    <div className="flex items-center justify-center min-h-[60vh]">
      <Loader2 className="w-12 h-12 text-primary animate-spin" />
    </div>
  );

  const sectors = stats?.sector_distribution ? Object.entries(stats.sector_distribution) : [];
  const states = stats?.state_distribution ? Object.entries(stats.state_distribution) : [];
  const riskDist = stats?.risk_distribution ? Object.entries(stats.risk_distribution) : [];
  const maxSector = sectors.length > 0 ? Math.max(...sectors.map(([, v]) => v as number)) : 1;

  return (
    <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: 20 }} className="max-w-7xl mx-auto px-6 py-12 space-y-12">
      <header>
        <h1 className="text-4xl md:text-5xl font-extrabold tracking-tight mb-2">Dataset <span className="text-primary-container">Analytics</span></h1>
        <p className="text-on-surface-variant text-lg">Real-time insights from {stats?.total_ngos?.toLocaleString() ?? '—'} NGOs across {stats?.total_states ?? '—'} states.</p>
      </header>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-6">
        {[
          { label: 'Total NGOs', value: stats?.total_ngos?.toLocaleString() || '0', icon: <Globe className="w-4 h-4" /> },
          { label: 'Sectors', value: stats?.total_sectors?.toString() || '0', icon: <Layers className="w-4 h-4" /> },
          { label: 'Anomalous', value: `${stats?.anomalous_count?.toLocaleString() || '0'} (${stats?.anomaly_rate_pct || 0}%)`, icon: <AlertTriangle className="w-4 h-4" /> },
          { label: 'Avg Score', value: stats?.avg_score?.toString() || '0', icon: <BarChart3 className="w-4 h-4" /> },
        ].map((s, i) => (
          <div key={i} className="bg-white p-6 rounded-2xl border border-outline-variant/10 shadow-sm">
            <div className="text-primary mb-3">{s.icon}</div>
            <p className="text-2xl font-extrabold mb-1">{s.value}</p>
            <p className="text-[10px] font-bold uppercase tracking-widest text-on-surface-variant">{s.label}</p>
          </div>
        ))}
      </div>

      <div className="grid lg:grid-cols-2 gap-8">
        <section className="bg-white p-8 rounded-2xl border border-outline-variant/10 shadow-sm">
          <h3 className="text-xl font-bold mb-6">Sector Distribution</h3>
          <div className="space-y-3">
            {sectors.slice(0, 12).map(([sector, count], i) => (
              <div key={i} className="flex items-center gap-4">
                <span className="text-xs font-medium text-on-surface-variant w-40 truncate">{sector as string}</span>
                <div className="flex-1 h-6 bg-surface-container-low rounded-full overflow-hidden">
                  <motion.div initial={{ width: 0 }} animate={{ width: `${((count as number) / maxSector) * 100}%` }}
                    transition={{ duration: 0.8, delay: i * 0.05 }}
                    className="h-full bg-gradient-to-r from-primary to-primary-container rounded-full" />
                </div>
                <span className="text-xs font-bold w-16 text-right">{(count as number).toLocaleString()}</span>
              </div>
            ))}
          </div>
        </section>

        <section className="bg-white p-8 rounded-2xl border border-outline-variant/10 shadow-sm">
          <h3 className="text-xl font-bold mb-6">State Distribution</h3>
          <div className="grid grid-cols-2 gap-4">
            {states.slice(0, 12).map(([state, count], i) => (
              <div key={i} className="flex justify-between items-center py-2 border-b border-outline-variant/10">
                <span className="font-bold">{state as string}</span>
                <span className="text-sm text-on-surface-variant">{(count as number).toLocaleString()}</span>
              </div>
            ))}
          </div>
        </section>

        <section className="bg-white p-8 rounded-2xl border border-outline-variant/10 shadow-sm">
          <h3 className="text-xl font-bold mb-6">Risk Level Distribution</h3>
          <div className="space-y-4">
            {riskDist.map(([level, count], i) => (
              <div key={i} className="flex items-center justify-between">
                <span className={`text-sm font-bold px-3 py-1 rounded-full ${(level as string).toLowerCase() === 'low' ? 'bg-green-50 text-green-600' : (level as string).toLowerCase() === 'medium' ? 'bg-amber-50 text-amber-600' : (level as string).toLowerCase() === 'high' ? 'bg-red-50 text-red-600' : 'bg-slate-50 text-slate-600'}`}>
                  {level as string}
                </span>
                <span className="font-bold">{(count as number).toLocaleString()}</span>
              </div>
            ))}
          </div>
        </section>

        <section className="bg-white p-8 rounded-2xl border border-outline-variant/10 shadow-sm">
          <h3 className="text-xl font-bold mb-6">Top NGOs by Income</h3>
          <div className="space-y-3">
            {(stats?.top_ngos_by_income || []).slice(0, 8).map((ngo: any, i: number) => (
              <div key={i} className="flex items-center gap-4 py-2 border-b border-outline-variant/10 last:border-0">
                <span className="w-6 h-6 bg-primary/10 text-primary rounded-full flex items-center justify-center text-xs font-bold">{i + 1}</span>
                <div className="flex-1 min-w-0">
                  <p className="font-bold text-sm truncate">{ngo.NGO_Name}</p>
                  <p className="text-[10px] text-on-surface-variant">{ngo.Sector} · {ngo.State}</p>
                </div>
                <span className="text-sm font-bold text-primary">${ngo.Income ? Math.round(Number(ngo.Income) / 1e9).toLocaleString() + 'B' : '—'}</span>
              </div>
            ))}
          </div>
        </section>
      </div>

      {/* Searchable NGO Table */}
      <section className="bg-white rounded-2xl border border-outline-variant/10 shadow-sm overflow-hidden">
        <div className="p-6 border-b border-outline-variant/10">
          <div className="flex flex-col md:flex-row gap-4 items-center justify-between">
            <h3 className="text-xl font-bold">NGO Registry ({totalNgos.toLocaleString()} results)</h3>
            <div className="flex gap-3">
              <div className="relative">
                <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-on-surface-variant" />
                <input value={query} onChange={e => { setQuery(e.target.value); setPage(1); }} placeholder="Search NGOs..."
                  className="pl-10 pr-4 py-2 bg-surface-container-low rounded-xl text-sm focus:ring-2 focus:ring-primary w-64" />
              </div>
              <select value={sectorFilter} onChange={e => { setSectorFilter(e.target.value); setPage(1); }}
                aria-label="Filter NGOs by sector"
                className="px-4 py-2 bg-surface-container-low rounded-xl text-sm focus:ring-2 focus:ring-primary">
                <option value="All">All Sectors</option>
                {sectors.map(([s]) => <option key={s as string} value={s as string}>{s as string}</option>)}
              </select>
            </div>
          </div>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left">
            <thead className="bg-surface-container-low text-[10px] font-bold uppercase tracking-widest text-on-surface-variant">
              <tr><th className="px-6 py-4">Name</th><th className="px-6 py-4">EIN</th><th className="px-6 py-4">State</th><th className="px-6 py-4">Sector</th><th className="px-6 py-4">Income</th><th className="px-6 py-4">Risk</th></tr>
            </thead>
            <tbody className="divide-y divide-outline-variant/10 text-sm">
              {ngosLoading && <tr><td colSpan={6} className="px-6 py-8 text-center"><Loader2 className="w-6 h-6 text-primary animate-spin mx-auto" /></td></tr>}
              {!ngosLoading && ngos.length === 0 && <tr><td colSpan={6} className="px-6 py-8 text-center text-on-surface-variant">No NGOs found.</td></tr>}
              {!ngosLoading && ngos.map((ngo, i) => (
                <tr key={i} className="hover:bg-surface-container-low transition-colors">
                  <td className="px-6 py-3 font-medium truncate max-w-[200px]">{ngo.NGO_Name}</td>
                  <td className="px-6 py-3 font-mono text-xs">{ngo.EIN}</td>
                  <td className="px-6 py-3">{ngo.State}</td>
                  <td className="px-6 py-3 text-xs">{ngo.Sector}</td>
                  <td className="px-6 py-3 font-bold">${ngo.Income ? Number(ngo.Income).toLocaleString() : '—'}</td>
                  <td className="px-6 py-3">
                    <span className={`text-xs font-bold px-2 py-1 rounded-full ${String(ngo.Risk_Level).toLowerCase() === 'low' ? 'bg-green-50 text-green-600' : String(ngo.Risk_Level).toLowerCase() === 'medium' ? 'bg-amber-50 text-amber-600' : String(ngo.Risk_Level).toLowerCase() === 'high' ? 'bg-red-50 text-red-600' : 'bg-slate-50 text-slate-600'}`}>
                      {ngo.Risk_Level || 'N/A'}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {totalPages > 1 && (
          <div className="p-4 border-t border-outline-variant/10 flex items-center justify-between">
            <button onClick={() => setPage(Math.max(1, page - 1))} disabled={page <= 1} className="px-4 py-2 text-sm font-bold text-primary hover:bg-surface-container-low rounded-lg disabled:opacity-30">← Previous</button>
            <span className="text-sm text-on-surface-variant">Page {page} of {totalPages}</span>
            <button onClick={() => setPage(Math.min(totalPages, page + 1))} disabled={page >= totalPages} className="px-4 py-2 text-sm font-bold text-primary hover:bg-surface-container-low rounded-lg disabled:opacity-30">Next →</button>
          </div>
        )}
      </section>
    </motion.div>
  );
};

// ─── Main App ─────────────────────────────────────────────────────────────────
export default function App() {
  const [screen, setScreen] = useState<Screen>('home');

  return (
    <div className="min-h-screen flex flex-col">
      <Navbar currentScreen={screen} setScreen={setScreen} />
      <main className="flex-grow">
        <AnimatePresence mode="wait">
          {screen === 'home' && <HomeScreen key="home" setScreen={setScreen} />}
          {screen === 'donate' && <DonateScreen key="donate" />}
          {screen === 'ngo' && <NGOScreen key="ngo" />}
          {screen === 'auditor' && <AuditorScreen key="auditor" />}
          {screen === 'explorer' && <ExplorerScreen key="explorer" />}
          {screen === 'analytics' && <DatasetScreen key="analytics" />}
        </AnimatePresence>
      </main>
      <Footer />
    </div>
  );
}
