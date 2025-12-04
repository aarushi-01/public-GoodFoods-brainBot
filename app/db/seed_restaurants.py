"""Seed script for GoodFoods restaurant chain with multiple branches."""

import random
from typing import List

from sqlalchemy.orm import Session

from app.db.models import (
    Branch,
    BranchHourlyStats,
    Restaurant,
    Table,
)


# GoodFoods is a single restaurant chain
RESTAURANT_NAME = "GoodFoods"
BRAND_NAME = "GoodFoods"

# 4 cities for GoodFoods branches
CITIES = ["Bangalore", "Mumbai", "Delhi", "Pune"]

# Areas within each city
AREAS = {
    "Bangalore": [
        "Indiranagar", "Koramangala", "Whitefield", "MG Road", "HSR Layout",
        "JP Nagar", "Brigade Road", "Marathahalli", "Electronic City", "BTM Layout",
        "Rajajinagar", "Malleshwaram", "Basavanagudi", "Jayanagar", "Vijayanagar"
    ],
    "Mumbai": [
        "Bandra", "Andheri", "Colaba", "Powai", "Lower Parel", "Juhu",
        "Worli", "Malad", "Goregaon", "Vashi", "Kurla", "Chembur",
        "Borivali", "Thane", "Navi Mumbai"
    ],
    "Delhi": [
        "Connaught Place", "Gurgaon", "Noida", "Saket", "Dwarka", "Rohini",
        "Rajouri Garden", "Hauz Khas", "Vasant Kunj", "Greater Kailash",
        "Lajpat Nagar", "Karol Bagh", "Chandni Chowk", "Pitampura", "Janakpuri"
    ],
    "Pune": [
        "Koregaon Park", "Hinjewadi", "Viman Nagar", "Baner", "Kothrud",
        "Aundh", "Wakad", "Hadapsar", "Magarpatta", "Kharadi",
        "FC Road", "JM Road", "Shivajinagar", "Pimpri", "Chinchwad"
    ],
}

# GoodFoods offers multiple cuisines - branches can specialize
CUISINE_OPTIONS = [
    ["North Indian", "Mughlai"],
    ["South Indian", "Andhra"],
    ["Chinese", "Pan-Asian"],
    ["Italian", "Continental"],
    ["Mexican", "Tex-Mex"],
    ["BBQ", "American"],
    ["Continental", "European"],
    ["Thai", "Pan-Asian"],
    ["Mediterranean", "Middle Eastern"],
    ["Fast Food", "Burgers"],
    ["Desserts", "Bakery"],
    ["North Indian", "Punjabi"],
    ["South Indian", "Kerala"],
    ["Chinese", "Sichuan"],
    ["Italian", "Pizza"],
]

# Branch features
FEATURES_OPTIONS = [
    {"has_bar": True, "outdoor": False, "family_friendly": True, "rating": 4.2},
    {"has_bar": True, "outdoor": True, "family_friendly": True, "rating": 4.5},
    {"has_bar": False, "outdoor": True, "family_friendly": True, "rating": 4.3},
    {"has_bar": True, "outdoor": False, "family_friendly": False, "rating": 4.0},
    {"has_bar": False, "outdoor": False, "family_friendly": True, "rating": 4.4},
    {"has_bar": True, "outdoor": True, "family_friendly": False, "rating": 4.6},
    {"has_bar": False, "outdoor": True, "family_friendly": True, "rating": 4.1},
    {"has_bar": True, "outdoor": False, "family_friendly": True, "rating": 4.7},
]

ZONES = ["indoor", "outdoor", "window", "private", "bar"]

# Peak hours by day (0=Monday, 6=Sunday)
PEAK_HOURS = {
    0: [19, 20, 21],  # Monday: 7-9 PM
    1: [19, 20, 21],  # Tuesday: 7-9 PM
    2: [19, 20, 21],  # Wednesday: 7-9 PM
    3: [19, 20, 21],  # Thursday: 7-9 PM
    4: [19, 20, 21, 22],  # Friday: 7-10 PM
    5: [12, 13, 19, 20, 21, 22],  # Saturday: 12-1 PM, 7-10 PM
    6: [12, 13, 19, 20, 21],  # Sunday: 12-1 PM, 7-9 PM
}


def generate_opening_hours() -> dict:
    """Generate realistic opening hours for GoodFoods branches."""
    return {
        "monday": {"open": "11:00", "close": "23:00"},
        "tuesday": {"open": "11:00", "close": "23:00"},
        "wednesday": {"open": "11:00", "close": "23:00"},
        "thursday": {"open": "11:00", "close": "23:00"},
        "friday": {"open": "11:00", "close": "00:00"},
        "saturday": {"open": "11:00", "close": "00:00"},
        "sunday": {"open": "12:00", "close": "23:00"},
    }


def generate_peak_time_stats(branch_id: int, db: Session) -> None:
    """Generate peak time statistics for a branch."""
    for day_of_week in range(7):  # 0-6 (Monday-Sunday)
        peak_hours = PEAK_HOURS.get(day_of_week, [19, 20, 21])
        
        for hour in range(24):
            if hour in peak_hours:
                # Peak hours: high occupancy (0.7-0.95), wait time (15-45 min)
                avg_occupancy = random.uniform(0.7, 0.95)
                avg_wait_minutes = random.randint(15, 45)
            elif hour in [12, 13]:  # Lunch hours
                # Lunch: moderate occupancy (0.5-0.75), wait time (5-20 min)
                avg_occupancy = random.uniform(0.5, 0.75)
                avg_wait_minutes = random.randint(5, 20)
            else:
                # Off-peak: low occupancy (0.2-0.5), minimal wait (0-10 min)
                avg_occupancy = random.uniform(0.2, 0.5)
                avg_wait_minutes = random.randint(0, 10)
            
            stats = BranchHourlyStats(
                branch_id=branch_id,
                day_of_week=day_of_week,
                hour=hour,
                avg_occupancy=round(avg_occupancy, 2),
                avg_wait_minutes=avg_wait_minutes,
            )
            db.add(stats)


def seed_goodfoods_restaurants(db: Session) -> None:
    """
    Seed GoodFoods restaurant chain with 10-15 branches per city (4 cities).
    Each branch has varying cuisines, capacities, ratings, and peak times.
    """
    branches_created = 0

    # Create or get GoodFoods restaurant
    restaurant = db.query(Restaurant).filter(Restaurant.name == RESTAURANT_NAME).first()
    if not restaurant:
        # GoodFoods offers a variety of cuisines
        all_cuisines = list(set([c for cuisine_list in CUISINE_OPTIONS for c in cuisine_list]))
        restaurant = Restaurant(
            name=RESTAURANT_NAME,
            brand_name=BRAND_NAME,
            cuisines=all_cuisines[:10],  # Top 10 cuisines
            description="GoodFoods - Multi-cuisine restaurant chain offering authentic flavors from around the world. Known for quality food, excellent service, and great ambiance.",
            is_active=True,
        )
        db.add(restaurant)
        db.flush()
        print(f"✓ Created restaurant: {RESTAURANT_NAME}")
    else:
        print(f"✓ Using existing restaurant: {RESTAURANT_NAME}")

    # Generate coordinates for cities
    city_coords = {
        "Bangalore": {"lat": 12.9716, "lon": 77.5946},
        "Mumbai": {"lat": 19.0760, "lon": 72.8777},
        "Delhi": {"lat": 28.6139, "lon": 77.2090},
        "Pune": {"lat": 18.5204, "lon": 73.8567},
    }

    # Create 10-15 branches per city
    for city in CITIES:
        num_branches = random.randint(10, 15)
        areas_used = set()
        
        for branch_num in range(num_branches):
            # Select unique area
            available_areas = [a for a in AREAS[city] if a not in areas_used]
            if not available_areas:
                # If all areas used, allow reuse
                available_areas = AREAS[city]
            
            area = random.choice(available_areas)
            areas_used.add(area)
            branch_name = f"{area} Outlet"

            # Check if branch already exists
            existing_branch = (
                db.query(Branch)
                .filter(Branch.restaurant_id == restaurant.id, Branch.name == branch_name, Branch.city == city)
                .first()
            )
            if existing_branch:
                continue

            # Vary branch characteristics
            # Capacity: 30-120 (mix of small, medium, large)
            capacity = random.choice([
                random.randint(30, 50),   # Small (30%)
                random.randint(50, 80),   # Medium (50%)
                random.randint(80, 120),   # Large (20%)
            ])
            
            # Cuisines: Each branch specializes in 1-3 cuisines
            branch_cuisines = random.choice(CUISINE_OPTIONS)
            if random.random() < 0.3:  # 30% chance of multi-cuisine
                branch_cuisines = random.sample(branch_cuisines, min(2, len(branch_cuisines)))
            
            # Features with rating
            features = random.choice(FEATURES_OPTIONS).copy()
            # Add some variation to rating (±0.2)
            base_rating = features.get("rating", 4.3)
            features["rating"] = round(base_rating + random.uniform(-0.2, 0.2), 1)
            features["rating"] = max(3.5, min(5.0, features["rating"]))  # Clamp between 3.5-5.0

            # Generate coordinates within city
            lat_base = city_coords[city]["lat"]
            lon_base = city_coords[city]["lon"]
            latitude = lat_base + random.uniform(-0.15, 0.15)
            longitude = lon_base + random.uniform(-0.15, 0.15)

            # Create branch
            branch = Branch(
                restaurant_id=restaurant.id,
                name=branch_name,
                address=f"{random.randint(1, 999)}, {area}, {city}",
                city=city,
                latitude=latitude,
                longitude=longitude,
                phone=f"+91{random.randint(9000000000, 9999999999)}",
                opening_hours=generate_opening_hours(),
                avg_turnover_minutes=random.randint(45, 90),
                max_capacity=capacity,
                features=features,
            )
            db.add(branch)
            db.flush()
            branches_created += 1

            # Create tables for this branch (based on capacity)
            # Roughly 1 table per 8-12 capacity
            num_tables = max(5, capacity // random.randint(8, 12))
            for table_num in range(1, num_tables + 1):
                # Table capacities: mostly 2, 4, 6, some 8
                capacity_weights = [2, 2, 2, 4, 4, 4, 6, 6, 8]
                table_capacity = random.choice(capacity_weights)
                zone = random.choice(ZONES[:4])  # indoor, outdoor, window, private

                table = Table(
                    branch_id=branch.id,
                    table_number=str(table_num),
                    capacity=table_capacity,
                    zone=zone,
                )
                db.add(table)

            # Generate peak time statistics
            generate_peak_time_stats(branch.id, db)

    # Commit all changes
    db.commit()
    print(f"✓ Created {branches_created} new branches")
    print(f"✓ Created tables for all branches")
    print(f"✓ Generated peak time statistics for all branches")


if __name__ == "__main__":
    """CLI entry point for seeding."""
    import sys

    from app.db.session import SessionLocal, init_db

    # Initialize database (create tables if needed)
    print("Initializing database...")
    init_db()

    # Create session and seed
    db = SessionLocal()
    try:
        print("Seeding GoodFoods restaurant chain...")
        seed_goodfoods_restaurants(db)
        print("✓ Seeding completed successfully!")
    except Exception as e:
        print(f"✗ Error during seeding: {e}")
        import traceback
        traceback.print_exc()
        db.rollback()
        sys.exit(1)
    finally:
        db.close()
