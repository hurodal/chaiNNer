import React, { memo } from 'react';
import { createContext } from 'use-context-selector';
import { useMemoObject } from '../hooks/useMemo';

interface InputContextState {
    /**
     * Whether the input is inactive (unused) due to some other input value.
     *
     * Such inactive inputs are usually not rendered, but they have to be if
     * they have a connection.
     */
    conditionallyInactive: boolean;
    /**
     * Whether the input is shown greyed out and cannot be changed, because the
     * condition of its group is not met (see `enabled_if_group`).
     */
    disabled?: boolean;
}

export const InputContext = createContext<Readonly<InputContextState>>({
    conditionallyInactive: false,
    disabled: false,
});

export const WithInputContext = memo(
    ({
        conditionallyInactive,
        disabled = false,
        children,
    }: React.PropsWithChildren<InputContextState>) => {
        const value = useMemoObject<InputContextState>({
            conditionallyInactive,
            disabled,
        });

        return <InputContext.Provider value={value}>{children}</InputContext.Provider>;
    }
);
