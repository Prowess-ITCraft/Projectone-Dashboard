import { cn } from '@/lib/utils';

/* The one place the company name and the copyright wording are kept. The year is read from the clock. */
const COMPANY = 'Prowess ITCraft Pvt Ltd';

export function Copyright({ className }) {
  return <p className={cn('copyright', className)}>{`© ${new Date().getFullYear()} ${COMPANY}. All rights reserved.`}</p>;
}
