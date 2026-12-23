# AGENT ERROR E-INCONS-GOLDEN

- phase: 03
- time: 2026-11-23 05:15:13
- problem: Golden case 9 (R04-MSE-REPEAT-LIMIT) contradicts rules.yml R04. The golden expects INSUFFICIENT_RECORD (programme_duration not in schema); rules.yml R04 carries a human override (UG limit 3, PG limit 1 by programme_level), so the compiled rules give ELIGIBLE. 182 of 183 golden cases agree.

## Evidence
```
  case 9 R04-MSE-REPEAT-LIMIT: golden=INSUFFICIENT_RECORD compiled=ELIGIBLE
    golden says: R04 limit depends on programme duration (programme_duration is not in the record schema), so the limit cannot be determined.
    compiled says: R04-MSE-REPEAT-LIMIT: requirement met. repeat_mse_attempts_used 1 is at most 3.
```

## What I need from you
Reply with ONE of: FIX (you changed the input), OVERRIDE <reason> (proceed anyway, recorded), or ABORT.
I will not continue until you answer.
