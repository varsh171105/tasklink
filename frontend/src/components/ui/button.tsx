import { cva, type VariantProps } from 'class-variance-authority'
import { Slot } from 'radix-ui'
import type * as React from 'react'

import { cn } from '@/lib/utils'

const buttonVariants = cva(
  'inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-full font-bold transition-colors disabled:pointer-events-none disabled:opacity-50 [&_svg]:size-4 [&_svg]:shrink-0 cursor-pointer',
  {
    variants: {
      variant: {
        agent: 'bg-agent text-white hover:bg-agent-deep',
        you: 'bg-you text-ink hover:brightness-95',
        ink: 'bg-ink text-white hover:bg-ink/90',
        outline: 'border-2 border-line bg-paper text-ink hover:border-ink-soft',
        ghost: 'text-ink-soft hover:bg-ink/5 hover:text-ink',
        danger: 'border-2 border-brick/30 bg-paper text-brick hover:bg-brick-tint',
      },
      size: {
        sm: 'h-9 px-4 text-sm',
        md: 'h-11 px-5 text-[15px]',
        lg: 'h-14 px-7 text-lg',
        icon: 'size-9',
      },
    },
    defaultVariants: { variant: 'agent', size: 'md' },
  },
)

function Button({
  className,
  variant,
  size,
  asChild = false,
  ...props
}: React.ComponentProps<'button'> & VariantProps<typeof buttonVariants> & { asChild?: boolean }) {
  const Comp = asChild ? Slot.Root : 'button'
  return <Comp data-slot="button" className={cn(buttonVariants({ variant, size, className }))} {...props} />
}

export { Button, buttonVariants }
