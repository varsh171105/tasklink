import type * as React from 'react'

import { cn } from '@/lib/utils'

function Input({ className, ...props }: React.ComponentProps<'input'>) {
  return (
    <input
      data-slot="input"
      className={cn(
        'h-11 w-full rounded-xl border-2 border-line bg-paper px-4 text-[15px] text-ink placeholder:text-ink-soft/70 outline-none transition-colors focus-visible:border-agent focus-visible:outline-none',
        className,
      )}
      {...props}
    />
  )
}

export { Input }
