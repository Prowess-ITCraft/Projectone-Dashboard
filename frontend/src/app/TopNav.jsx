import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { CaretDownIcon, MagnifyingGlassIcon, MoonIcon, SunIcon } from '@phosphor-icons/react';
import { LOGO } from '@/lib/logo';
import { NotificationBell } from './NotificationBell';
import { ProfileMenu } from './ProfileMenu';

/* A tab that holds other pages (Questionnaire): a button that opens their links underneath */
function TabMenu({ item, activeId }) {
  const wrap = useRef(null);
  const trigger = useRef(null);
  const [open, setOpen] = useState(false);
  const inside = item.children.some((c) => c.id === activeId);

  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e) => {
      if (e.key !== 'Escape') return;
      setOpen(false);
      trigger.current?.focus();
    };
    const onClick = (e) => wrap.current && !wrap.current.contains(e.target) && setOpen(false);
    window.addEventListener('keydown', onKey);
    window.addEventListener('mousedown', onClick);
    return () => {
      window.removeEventListener('keydown', onKey);
      window.removeEventListener('mousedown', onClick);
    };
  }, [open]);

  return (
    <div className="topnav-group" ref={wrap}>
      <button
        ref={trigger}
        type="button"
        className={`topnav-tab${inside ? ' active' : ''}`}
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        {item.title}
        <CaretDownIcon size={12} weight="bold" aria-hidden="true" />
      </button>
      {open && (
        <div className="topnav-menu">
          {item.children.map((child) => (
            <Link key={child.id} to={child.id} aria-current={child.id === activeId ? 'page' : undefined} onClick={() => setOpen(false)}>
              {child.title}
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}

/*
  Desktop navigation across the top: logo, the same pages the menu offers this person (`groups` from navGroups),
  search, theme, alerts and the account menu. Phones keep the drawer and the bottom bar instead.
*/
export function TopNav({ groups, activeId, home, dark, onToggleTheme, onSearch, onReset }) {
  return (
    <header className="topnav">
      <Link to={home} className="topnav-brand" aria-label="ProjectOne home">
        <img src={LOGO} alt="" />
        <span>ProjectOne</span>
      </Link>
      <nav className="topnav-tabs" aria-label="Main">
        {groups
          .flatMap((g) => g.items)
          .map((item) =>
            item.children ? (
              <TabMenu key={item.id} item={item} activeId={activeId} />
            ) : (
              <Link
                key={item.id}
                to={item.id}
                className={`topnav-tab${item.id === activeId ? ' active' : ''}`}
                aria-current={item.id === activeId ? 'page' : undefined}
              >
                {item.title}
              </Link>
            ),
          )}
      </nav>
      <div className="topnav-tools">
        <button type="button" className="search-trigger" onClick={onSearch}>
          <MagnifyingGlassIcon size={15} aria-hidden="true" />
          <span>Search</span>
          <kbd>Ctrl K</kbd>
        </button>
        <button
          type="button"
          className="icon-btn"
          aria-label={dark ? 'Switch to light theme' : 'Switch to dark theme'}
          title={dark ? 'Switch to light theme' : 'Switch to dark theme'}
          onClick={onToggleTheme}
        >
          {dark ? <SunIcon size={18} aria-hidden="true" /> : <MoonIcon size={18} aria-hidden="true" />}
        </button>
        <NotificationBell />
        <ProfileMenu onReset={onReset} showCopyright />
      </div>
    </header>
  );
}
