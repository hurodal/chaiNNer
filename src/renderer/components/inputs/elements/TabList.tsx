import { TabList as ChakraTabList, Tab, TabIndicator, Tabs } from '@chakra-ui/react';
import { memo, useEffect, useMemo } from 'react';
import { Condition, DropDownInput, InputSchemaValue } from '../../../../common/common-types';
import { EMPTY_ARRAY } from '../../../../common/util';

export interface TabListProps {
    value: InputSchemaValue;
    onChange: (value: InputSchemaValue) => void;
    isDisabled?: boolean;
    options: DropDownInput['options'];
    /**
     * Tests the conditions of the options. Tabs whose condition is not met are shown
     * disabled (greyed out) and cannot be selected.
     */
    testCondition?: (condition: Condition) => boolean;
}

export const TabList = memo(
    ({ value, onChange, isDisabled, options, testCondition }: TabListProps) => {
        let selection = options.findIndex((o) => o.value === value);
        if (selection === -1) selection = 0;

        const unavailableOptions = useMemo((): readonly InputSchemaValue[] => {
            if (!testCondition) return EMPTY_ARRAY;
            const unavailable = options
                .filter((o) => o.condition != null && !testCondition(o.condition))
                .map((o) => o.value);
            return unavailable.length === 0 ? EMPTY_ARRAY : unavailable;
        }, [options, testCondition]);

        useEffect(() => {
            if (unavailableOptions.includes(value)) {
                // the selected tab is not available, so select the first one that is
                const firstAvailable = options.find((o) => !unavailableOptions.includes(o.value));
                if (firstAvailable) {
                    onChange(firstAvailable.value);
                }
            }
        }, [value, onChange, options, unavailableOptions]);

        const handleTabClick = (index: number, event: React.MouseEvent) => {
            if (event.button === 0) {
                // Check if left mouse button was clicked
                const selectedValue = options[index]?.value as InputSchemaValue | undefined;
                if (selectedValue !== undefined && !unavailableOptions.includes(selectedValue)) {
                    onChange(selectedValue);
                }
            }
        };

        return (
            <Tabs
                isFitted
                className="nodrag"
                index={selection}
                mt="-0.25rem"
                mx="-0.5rem"
                pb={1}
                position="relative"
                pt={1}
                size="sm"
                variant="unstyled"
            >
                <ChakraTabList
                    borderBottom="1px solid"
                    borderColor="var(--chakra-colors-chakra-border-color)"
                >
                    {options.map((o, i) => {
                        const selected = i === selection;

                        return (
                            <Tab
                                isDisabled={isDisabled || unavailableOptions.includes(o.value)}
                                key={o.option}
                                opacity={selected ? 1 : 0.8}
                                px={2}
                                onMouseDown={(event) => handleTabClick(i, event)}
                            >
                                {o.option}
                            </Tab>
                        );
                    })}
                </ChakraTabList>
                <TabIndicator
                    bg="currentColor"
                    height="2px"
                    mt="-2px"
                    opacity={0.8}
                />
            </Tabs>
        );
    }
);
