import type * as React from 'react'

import { cn } from '@/lib/utils'

function Textarea({ className, ...props }: React.ComponentProps<'textarea'>) {
  return (
    <textarea
      data-slot="textarea"
      className={cn(
        'w-full resize-none bg-transparent text-ink placeholder:text-ink-soft/60 outline-none focus-visible:outline-none',
        className,
      )}
      {...props}
    />
  )
}

export { Textarea }
