import React from 'react';

/** The animals a reader can choose as their picture (user, 2026-12-27), drawn for Echo. */
const DRAWINGS: Record<string, React.ReactNode> = {
  fox: (
    <>
      <rect width="64" height="64" fill="#C3CFBD" />
      <path d="M13 12l15 12-13 14zM51 12L36 24l13 14z" fill="#B8602F"/>
      <path d="M17 18l7 7-7 6zM47 18l-7 7 7 6z" fill="#5a3322"/>
      <path d="M12 32q20-18 40 0-4 16-20 24Q16 48 12 32z" fill="#C97038"/>
      <path d="M12 32q12 2 20 24Q16 48 12 32zM52 32q-12 2-20 24 16-8 20-24z" fill="#F6EBDA"/>
      <circle cx="23" cy="34" r="2.4" fill="#2b2320"/>
      <circle cx="41" cy="34" r="2.4" fill="#2b2320"/>
      <ellipse cx="32" cy="53" rx="3.6" ry="2.8" fill="#2b2320"/>
    </>
  ),
  owl: (
    <>
      <rect width="64" height="64" fill="#3F4F66" />
      <path d="M14 14q8 6 18 5 10 1 18-5 3 10 1 19 1 23-19 24Q12 56 13 33q-2-9 1-19z" fill="#8A6B4C"/>
      <path d="M20 44q12-6 24 0-2 12-12 13-10-1-12-13z" fill="#D8C3A0"/>
      <circle cx="23" cy="31" r="9.5" fill="#F3E7CF"/>
      <circle cx="41" cy="31" r="9.5" fill="#F3E7CF"/>
      <circle cx="23" cy="31" r="4.4" fill="#2b2320"/>
      <circle cx="41" cy="31" r="4.4" fill="#2b2320"/>
      <circle cx="24.6" cy="29.4" r="1.4" fill="#fff"/>
      <circle cx="42.6" cy="29.4" r="1.4" fill="#fff"/>
      <path d="M32 35l-3.6 4.5L32 45l3.6-5.5z" fill="#D9A04A"/>
    </>
  ),
  cat: (
    <>
      <rect width="64" height="64" fill="#D9B9A6" />
      <path d="M14 11l14 11-13 13zM50 11L36 22l13 13z" fill="#4A4650"/>
      <path d="M18 18l6 5-6 6zM46 18l-6 5 6 6z" fill="#C98E86"/>
      <ellipse cx="32" cy="38" rx="20" ry="17" fill="#4A4650"/>
      <ellipse cx="23.5" cy="36" rx="4.2" ry="4.8" fill="#D8C66A"/>
      <ellipse cx="40.5" cy="36" rx="4.2" ry="4.8" fill="#D8C66A"/>
      <ellipse cx="23.5" cy="36" rx="1.5" ry="4" fill="#211e24"/>
      <ellipse cx="40.5" cy="36" rx="1.5" ry="4" fill="#211e24"/>
      <path d="M29.5 43h5L32 46z" fill="#C98E86"/>
      <path d="M32 46q-3 4-6 1.5M32 46q3 4 6 1.5" stroke="#C9C3CC" strokeWidth="1.4" fill="none" strokeLinecap="round"/>
    </>
  ),
  bear: (
    <>
      <rect width="64" height="64" fill="#B9A15F" />
      <circle cx="16" cy="19" r="8" fill="#6B4A35"/>
      <circle cx="48" cy="19" r="8" fill="#6B4A35"/>
      <circle cx="16" cy="19" r="4" fill="#A77C5B"/>
      <circle cx="48" cy="19" r="4" fill="#A77C5B"/>
      <circle cx="32" cy="36" r="20" fill="#7A563E"/>
      <ellipse cx="32" cy="44" rx="10" ry="8" fill="#D9BD98"/>
      <circle cx="23.5" cy="33" r="2.4" fill="#2b2320"/>
      <circle cx="40.5" cy="33" r="2.4" fill="#2b2320"/>
      <ellipse cx="32" cy="40.5" rx="4" ry="2.8" fill="#2b2320"/>
      <path d="M32 43v3m-4 1q4 3 8 0" stroke="#2b2320" strokeWidth="1.5" fill="none" strokeLinecap="round"/>
    </>
  ),
  rabbit: (
    <>
      <rect width="64" height="64" fill="#8FA6B2" />
      <ellipse cx="24" cy="15" rx="5.5" ry="15" fill="#EDE3D6"/>
      <ellipse cx="40" cy="15" rx="5.5" ry="15" fill="#EDE3D6"/>
      <ellipse cx="24" cy="16" rx="2.6" ry="10.5" fill="#D9A79C"/>
      <ellipse cx="40" cy="16" rx="2.6" ry="10.5" fill="#D9A79C"/>
      <ellipse cx="32" cy="41" rx="18" ry="16" fill="#F5EDE2"/>
      <circle cx="20.5" cy="45" r="3.4" fill="#EBC3B8"/>
      <circle cx="43.5" cy="45" r="3.4" fill="#EBC3B8"/>
      <circle cx="24" cy="38" r="2.4" fill="#2b2320"/>
      <circle cx="40" cy="38" r="2.4" fill="#2b2320"/>
      <path d="M29.4 43h5.2L32 46z" fill="#B9736A"/>
      <path d="M32 46v3" stroke="#8b6d62" strokeWidth="1.4"/>
    </>
  ),
  penguin: (
    <>
      <rect width="64" height="64" fill="#E3CFA0" />
      <path d="M10 66V34Q10 9 32 9t22 25v32z" fill="#2F3540"/>
      <path d="M32 24q-4-7-10-4-8 5-6 18 2 14 0 28h32q-2-14 0-28 2-13-6-18-6-3-10 4z" fill="#F6F0E4"/>
      <circle cx="24" cy="31" r="2.4" fill="#2b2320"/>
      <circle cx="40" cy="31" r="2.4" fill="#2b2320"/>
      <path d="M26 37h12l-6 7z" fill="#D8903A"/>
    </>
  ),
  dog: (
    <>
      <rect width="64" height="64" fill="#A9BFC4" />
      <ellipse cx="32" cy="36" rx="18" ry="19" fill="#E9D3AE"/>
      <path d="M19 19q-12-1-12 13 0 12 7 13 6-6 8-22zM45 19q12-1 12 13 0 12-7 13-6-6-8-22z" fill="#8A5A3C"/>
      <ellipse cx="32" cy="45" rx="10.5" ry="8.5" fill="#F8EFDF"/>
      <circle cx="24" cy="34" r="2.4" fill="#2b2320"/>
      <circle cx="40" cy="34" r="2.4" fill="#2b2320"/>
      <ellipse cx="32" cy="41" rx="4.2" ry="3" fill="#2b2320"/>
      <path d="M32 44v3m-4.5 0q4.5 4 9 0" stroke="#2b2320" strokeWidth="1.5" fill="none" strokeLinecap="round"/>
    </>
  ),
  panda: (
    <>
      <rect width="64" height="64" fill="#8FA889" />
      <circle cx="16" cy="18" r="7.5" fill="#2F2C30"/>
      <circle cx="48" cy="18" r="7.5" fill="#2F2C30"/>
      <ellipse cx="32" cy="36" rx="21" ry="19" fill="#F7F1E6"/>
      <ellipse cx="22.5" cy="35" rx="5.5" ry="7" fill="#2F2C30" transform="rotate(25 22.5 35)"/>
      <ellipse cx="41.5" cy="35" rx="5.5" ry="7" fill="#2F2C30" transform="rotate(-25 41.5 35)"/>
      <circle cx="23.5" cy="34" r="1.9" fill="#F7F1E6"/>
      <circle cx="40.5" cy="34" r="1.9" fill="#F7F1E6"/>
      <ellipse cx="32" cy="43" rx="3.2" ry="2.3" fill="#2F2C30"/>
      <path d="M28.5 47q3.5 3 7 0" stroke="#2F2C30" strokeWidth="1.5" fill="none" strokeLinecap="round"/>
    </>
  ),
  lion: (
    <>
      <rect width="64" height="64" fill="#7F96A8" />
      <circle cx="49.0" cy="34.0" r="8" fill="#A8622C"/>
      <circle cx="45.8" cy="44.0" r="8" fill="#A8622C"/>
      <circle cx="37.3" cy="50.2" r="8" fill="#A8622C"/>
      <circle cx="26.7" cy="50.2" r="8" fill="#A8622C"/>
      <circle cx="18.2" cy="44.0" r="8" fill="#A8622C"/>
      <circle cx="15.0" cy="34.0" r="8" fill="#A8622C"/>
      <circle cx="18.2" cy="24.0" r="8" fill="#A8622C"/>
      <circle cx="26.7" cy="17.8" r="8" fill="#A8622C"/>
      <circle cx="37.3" cy="17.8" r="8" fill="#A8622C"/>
      <circle cx="45.8" cy="24.0" r="8" fill="#A8622C"/>
      <circle cx="32" cy="35" r="16.5" fill="#E2B25E"/>
      <ellipse cx="32" cy="42" rx="8" ry="6.5" fill="#F5E4BD"/>
      <circle cx="25.5" cy="32" r="2.2" fill="#2b2320"/>
      <circle cx="38.5" cy="32" r="2.2" fill="#2b2320"/>
      <path d="M28.5 38h7L32 41.5z" fill="#6A3B22"/>
      <path d="M32 41.5q-3 4-6 1.5M32 41.5q3 4 6 1.5" stroke="#6A3B22" strokeWidth="1.4" fill="none" strokeLinecap="round"/>
    </>
  ),
  koala: (
    <>
      <rect width="64" height="64" fill="#D2B48C" />
      <circle cx="13" cy="25" r="10.5" fill="#8C939B"/>
      <circle cx="51" cy="25" r="10.5" fill="#8C939B"/>
      <circle cx="13" cy="26" r="6" fill="#E6CFC8"/>
      <circle cx="51" cy="26" r="6" fill="#E6CFC8"/>
      <ellipse cx="32" cy="36" rx="18.5" ry="18" fill="#9CA3AB"/>
      <circle cx="22.5" cy="33" r="2.4" fill="#2b2320"/>
      <circle cx="41.5" cy="33" r="2.4" fill="#2b2320"/>
      <ellipse cx="32" cy="38.5" rx="4.2" ry="6.5" fill="#2f2c30"/>
      <path d="M28.5 48q3.5 2.5 7 0" stroke="#2f2c30" strokeWidth="1.5" fill="none" strokeLinecap="round"/>
    </>
  ),
  frog: (
    <>
      <rect width="64" height="64" fill="#E0C48F" />
      <circle cx="20" cy="22" r="9" fill="#6E8F57"/>
      <circle cx="44" cy="22" r="9" fill="#6E8F57"/>
      <ellipse cx="32" cy="38" rx="22" ry="16.5" fill="#6E8F57"/>
      <circle cx="20" cy="21" r="5.5" fill="#F7F1E0"/>
      <circle cx="44" cy="21" r="5.5" fill="#F7F1E0"/>
      <circle cx="20.5" cy="21.5" r="2.7" fill="#2b2320"/>
      <circle cx="43.5" cy="21.5" r="2.7" fill="#2b2320"/>
      <path d="M18 40q14 11 28 0" stroke="#35502C" strokeWidth="2" fill="none" strokeLinecap="round"/>
      <circle cx="17.5" cy="36.5" r="2.6" fill="#D99C80"/>
      <circle cx="46.5" cy="36.5" r="2.6" fill="#D99C80"/>
      <circle cx="30" cy="34" r=".9" fill="#35502C"/>
      <circle cx="34" cy="34" r=".9" fill="#35502C"/>
    </>
  ),
  hedgehog: (
    <>
      <rect width="64" height="64" fill="#9DB08F" />
      <path d="M12.9 44.5L6.7 42.9L11.6 38.6L6.1 35.1L12.0 32.5L7.8 27.5L14.2 26.8L11.7 20.8L18.0 22.0L17.3 15.5L23.1 18.5L24.3 12.2L28.9 16.7L32.0 11.0L35.1 16.7L39.7 12.2L40.9 18.5L46.7 15.5L46.0 22.0L52.3 20.8L49.8 26.8L56.2 27.5L52.0 32.5L57.9 35.1L52.4 38.6L57.3 42.9L51.1 44.5L50 50H14z" fill="#5E4636"/>
      <ellipse cx="32" cy="42" rx="16" ry="14" fill="#EBD3AC"/>
      <circle cx="17.5" cy="33" r="4" fill="#C79C74"/>
      <circle cx="46.5" cy="33" r="4" fill="#C79C74"/>
      <circle cx="25" cy="39" r="2.4" fill="#2b2320"/>
      <circle cx="39" cy="39" r="2.4" fill="#2b2320"/>
      <ellipse cx="32" cy="45.5" rx="3.6" ry="2.8" fill="#2b2320"/>
      <path d="M28.5 50q3.5 2.5 7 0" stroke="#2b2320" strokeWidth="1.5" fill="none" strokeLinecap="round"/>
    </>
  ),
  // To win with achievements (lib/achievements.ts REWARDS).
  dragon: (
    <>
      <rect width="64" height="64" fill="#E3C9A0" />
      <path d="M20 20L14 7l12 8zM44 20L50 7l-12 8z" fill="#E8D9B0"/>
      <path d="M27 15l5-8 5 8z" fill="#A8553F"/>
      <path d="M12 30l-7-5 3 13zM52 30l7-5-3 13z" fill="#A8553F"/>
      <ellipse cx="32" cy="31" rx="18" ry="17" fill="#5F8A6B"/>
      <ellipse cx="32" cy="44" rx="14" ry="10" fill="#86AD85"/>
      <circle cx="24" cy="30" r="2.4" fill="#2b2320"/>
      <circle cx="40" cy="30" r="2.4" fill="#2b2320"/>
      <circle cx="27" cy="41" r="1.5" fill="#2F4A38"/>
      <circle cx="37" cy="41" r="1.5" fill="#2F4A38"/>
      <path d="M25 47q7 5 14 0" stroke="#2F4A38" strokeWidth="1.6" fill="none" strokeLinecap="round"/>
    </>
  ),
  whale: (
    <>
      <rect width="64" height="64" fill="#C9DAD8" />
      <path d="M32 20q-1-9-8-10M32 20q1-9 8-10" stroke="#5E8FA3" strokeWidth="3" fill="none" strokeLinecap="round"/>
      <path d="M10 40q0-20 22-20t22 20q0 16-22 16T10 40z" fill="#3F6780"/>
      <path d="M12 45q20 8 40 0-3 11-20 11T12 45z" fill="#E6EDE8"/>
      <path d="M20 49v5M26 50.5v5M32 51v5M38 50.5v5M44 49v5" stroke="#B4C6C6" strokeWidth="1.2"/>
      <circle cx="19" cy="38" r="2.4" fill="#2b2320"/>
      <circle cx="45" cy="38" r="2.4" fill="#2b2320"/>
      <path d="M28 42q4 3 8 0" stroke="#1F3646" strokeWidth="1.5" fill="none" strokeLinecap="round"/>
    </>
  ),
  unicorn: (
    <>
      <rect width="64" height="64" fill="#5B5675" />
      <path d="M29 18l3-15 3 15z" fill="#E0B65A"/>
      <path d="M19 22l-3-11 10 7zM45 22l3-11-10 7z" fill="#EDE6DC"/>
      <path d="M18 30q-9 8-4 24 6-3 8-10zM22 18q10-7 20 0-3 8-10 8t-10-8z" fill="#C78A9B"/>
      <path d="M18 30q0-13 14-13t14 13q0 8-4 13-1 12-10 12t-10-12q-4-5-4-13z" fill="#F6F0E7"/>
      <path d="M24 18q8-5 16 0-2 7-8 7t-8-7z" fill="#C78A9B"/>
      <ellipse cx="32" cy="48" rx="8.5" ry="6.5" fill="#EBD3CC"/>
      <circle cx="24" cy="34" r="2.4" fill="#2b2320"/>
      <circle cx="40" cy="34" r="2.4" fill="#2b2320"/>
      <circle cx="29" cy="47" r="1.2" fill="#6B4A4A"/>
      <circle cx="35" cy="47" r="1.2" fill="#6B4A4A"/>
    </>
  ),
};

/** Decoration only: the reader's name or the button beside it says what it is. */
export const Avatar: React.FC<{ id: string; className?: string }> = ({ id, className = 'h-10 w-10' }) => (
  <svg viewBox="0 0 64 64" aria-hidden="true" data-avatar={id} className={`shrink-0 overflow-hidden rounded-full ${className}`}>
    {DRAWINGS[id] ?? DRAWINGS.fox}
  </svg>
);
