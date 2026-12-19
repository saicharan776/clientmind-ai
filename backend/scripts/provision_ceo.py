"""Generate operator-only SQL for review. No credentials or network access required."""
import argparse
import re
from uuid import UUID


def binding_sql(user_id: UUID, operator: str, reason: str, rotate: bool) -> str:
    for label in (operator, reason):
        if not re.fullmatch(r"[A-Za-z0-9_. -]{1,100}", label):
            raise ValueError("Use a short operator label and reason without special characters")
    action = "rotated" if rotate else "bound"
    return f"""begin;
select public.bind_platform_ceo('{user_id}'::uuid, '{operator}', {str(rotate).lower()});
insert into public.events(actor_kind, action, object_kind, object_id, trace_id, result, reason_code, metadata)
values ('system', 'platform.ceo.{action}', 'platform_principal', '{user_id}', gen_random_uuid(),
        'allowed', '{reason}', jsonb_build_object('operator','{operator}'::text));
commit;"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--user-id", type=UUID, required=True)
    parser.add_argument("--operator", required=True)
    parser.add_argument("--reason", required=True)
    parser.add_argument("--rotate", action="store_true")
    args = parser.parse_args()
    print(binding_sql(args.user_id, args.operator, args.reason, args.rotate))
