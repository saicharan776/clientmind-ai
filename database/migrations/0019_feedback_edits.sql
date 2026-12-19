-- Keep ownership and publication identifiers immutable during rating edits.
grant update (rating, comment) on public.feedback to service_role;
