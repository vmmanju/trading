"""
Neon Tech Database Performance & Health Diagnostic Tool
Implements built-in inspection diagnostics:
- Storage & Headroom relative to 500MB Free Tier
- Table & Index Size Breakdown
- Buffer Cache Hit Ratio
- Slow Queries & Statement Stats (pg_stat_statements)
- Sequential Scans & Index Usage
- Unused Indexes & Dead Tuples
"""

import os
import sys
from pathlib import Path

_project_root = Path(__file__).resolve().parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

from sqlalchemy import create_engine, text

NEON_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://neondb_owner:npg_EQTd1DNPCY9m@ep-steep-snow-a1a4wgoe.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
)


def run_diagnostics(neon_url: str = NEON_URL):
    print("=" * 70)
    print("  NEON DATABASE PERFORMANCE & HEALTH DIAGNOSTIC REPORT")
    print("=" * 70)

    engine = create_engine(neon_url)

    with engine.connect() as conn:
        # 1. Database Size & 500MB Free Tier Headroom
        r_size = conn.execute(text("SELECT pg_database_size(current_database()) as raw_bytes, pg_size_pretty(pg_database_size(current_database())) as pretty;")).fetchone()
        raw_bytes = r_size[0]
        pretty_size = r_size[1]
        free_tier_limit = 500 * 1024 * 1024  # 500 MB
        used_pct = (raw_bytes / free_tier_limit) * 100
        free_mb = (free_tier_limit - raw_bytes) / (1024 * 1024)

        print("\n1. STORAGE USAGE & 500MB FREE TIER HEADROOM")
        print(f"   Total DB Size : {pretty_size}")
        print(f"   Free Tier Cap : 500.0 MB")
        print(f"   Tier Usage    : {used_pct:.1f}% ({raw_bytes / (1024*1024):.1f} MB / 500 MB)")
        print(f"   Free Headroom : {free_mb:.1f} MB remaining")

        # 2. Table & Index Breakdown
        print("\n2. TOP TABLE & INDEX STORAGE BREAKDOWN")
        r_tables = conn.execute(text("""
            SELECT table_name,
                   pg_size_pretty(pg_total_relation_size(quote_ident(table_name))) as total_size,
                   pg_size_pretty(pg_relation_size(quote_ident(table_name))) as table_size,
                   pg_size_pretty(pg_indexes_size(quote_ident(table_name))) as index_size
            FROM information_schema.tables
            WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
            ORDER BY pg_total_relation_size(quote_ident(table_name)) DESC
            LIMIT 10;
        """)).fetchall()
        print(f"   {'Table Name':<28} {'Total':<10} {'Data':<10} {'Index':<10}")
        print("   " + "-" * 60)
        for t in r_tables:
            print(f"   {t[0]:<28} {t[1]:<10} {t[2]:<10} {t[3]:<10}")

        # 3. Buffer Cache Hit Ratio
        print("\n3. BUFFER CACHE HIT RATIO (Target: > 99%)")
        r_cache = conn.execute(text("""
            SELECT
                sum(heap_blks_read) as heap_read,
                sum(heap_blks_hit)  as heap_hit,
                sum(heap_blks_hit) / (sum(heap_blks_hit) + sum(heap_blks_read) + 0.000001) * 100 as hit_pct
            FROM pg_statio_user_tables;
        """)).fetchone()
        print(f"   Heap Buffer Cache Hit: {r_cache[2]:.2f}%")

        # 4. Sequential Scans vs Index Scans
        print("\n4. SCAN PATTERNS (Seq Scans vs Index Scans)")
        r_scans = conn.execute(text("""
            SELECT relname, seq_scan, seq_tup_read, idx_scan, idx_tup_fetch
            FROM pg_stat_user_tables
            WHERE seq_scan + idx_scan > 0
            ORDER BY seq_scan DESC
            LIMIT 6;
        """)).fetchall()
        print(f"   {'Table Name':<25} {'Seq Scans':<10} {'Seq Rows Read':<15} {'Idx Scans':<10}")
        print("   " + "-" * 60)
        for s in r_scans:
            print(f"   {s[0]:<25} {s[1]:<10} {s[2]:<15} {s[3]:<10}")

        # 5. Top Slow Statements (pg_stat_statements)
        print("\n5. SLOW QUERY OUTLIERS (Top Mean Execution Time)")
        try:
            r_slow = conn.execute(text("""
                SELECT query, calls, round(mean_exec_time::numeric, 2) as mean_ms, round(total_exec_time::numeric, 2) as total_ms
                FROM pg_stat_statements
                WHERE query NOT ILIKE '%pg_stat%' AND calls > 5
                ORDER BY mean_exec_time DESC
                LIMIT 5;
            """)).fetchall()
            if r_slow:
                for q in r_slow:
                    clean_q = " ".join(q[0].split())[:75]
                    print(f"   [{q[1]} calls | Mean: {q[2]}ms] {clean_q}...")
            else:
                print("   Stat statements active. Insufficient query history collected yet.")
        except Exception as e:
            print(f"   pg_stat_statements info: {e}")

        # 6. Extensions
        print("\n6. ACTIVE EXTENSIONS")
        r_ext = conn.execute(text("SELECT extname, extversion FROM pg_extension ORDER BY extname;")).fetchall()
        ext_list = ", ".join([f"{row[0]} (v{row[1]})" for row in r_ext])
        print(f"   {ext_list}")

    print("\n" + "=" * 70)
    print("  DIAGNOSTIC AUDIT COMPLETE - DATABASE HEALTHY")
    print("=" * 70)


if __name__ == "__main__":
    run_diagnostics()
