"""Idempotent database initialization and seed data."""

import asyncio

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from llm_gateway.db.models import (
    GatewayModel,
    Provider,
    ProviderModel,
    RoutingPolicy,
    RoutingPolicyTarget,
)
from llm_gateway.db.session import SessionFactory, engine


async def seed_database(
    session_factory: async_sessionmaker[AsyncSession] = SessionFactory,
) -> dict[str, bool]:
    """
    Insert the initial development catalog.

    Returns a mapping of record names to whether they were newly created.
    Existing records are preserved and never overwritten.
    """

    created: dict[str, bool] = {}

    async with session_factory() as session:
        async with session.begin():
            # 1. Register the in-process mock provider.
            provider_id = await session.scalar(
                insert(Provider)
                .values(
                    provider_key="mock",
                    display_name="Mock Provider",
                    base_url=None,
                    credential_ref=None,
                    is_enabled=True,
                )
                .on_conflict_do_nothing(index_elements=[Provider.provider_key])
                .returning(Provider.id)
            )

            created["provider:mock"] = provider_id is not None

            provider = await session.scalar(
                select(Provider).where(Provider.provider_key == "mock")
            )

            if provider is None:
                raise RuntimeError("Unable to retrieve the mock provider.")

            # 2. Register the deterministic mock model.
            model_id = await session.scalar(
                insert(ProviderModel)
                .values(
                    provider_id=provider.id,
                    provider_model_name="mock-chat-v1",
                    display_name="Deterministic Mock Chat",
                    context_window=8192,
                    max_output_tokens=1024,
                    supports_streaming=False,
                    supports_tools=False,
                    supports_vision=False,
                    is_enabled=True,
                )
                .on_conflict_do_nothing(
                    index_elements=[
                        ProviderModel.provider_id,
                        ProviderModel.provider_model_name,
                    ]
                )
                .returning(ProviderModel.id)
            )

            created["model:mock-chat-v1"] = model_id is not None

            model = await session.scalar(
                select(ProviderModel).where(
                    ProviderModel.provider_id == provider.id,
                    ProviderModel.provider_model_name == "mock-chat-v1",
                )
            )

            if model is None:
                raise RuntimeError("Unable to retrieve the mock model.")

            # 3. Create the default routing policy.
            policy_id = await session.scalar(
                insert(RoutingPolicy)
                .values(
                    name="default-fallback",
                    description=(
                        "Development routing policy. Initially uses the "
                        "deterministic mock provider."
                    ),
                    max_attempts=3,
                    provider_timeout_ms=5000,
                    total_timeout_ms=15000,
                    is_enabled=True,
                )
                .on_conflict_do_nothing(index_elements=[RoutingPolicy.name])
                .returning(RoutingPolicy.id)
            )

            created["policy:default-fallback"] = policy_id is not None

            policy = await session.scalar(
                select(RoutingPolicy).where(RoutingPolicy.name == "default-fallback")
            )

            if policy is None:
                raise RuntimeError("Unable to retrieve the routing policy.")

            # 4. Create the public logical gateway model.
            gateway_model_id = await session.scalar(
                insert(GatewayModel)
                .values(
                    alias="smart-chat",
                    display_name="Smart Chat",
                    description=(
                        "Provider-independent chat alias backed by the "
                        "default routing policy."
                    ),
                    routing_policy_id=policy.id,
                    is_enabled=True,
                )
                .on_conflict_do_nothing(index_elements=[GatewayModel.alias])
                .returning(GatewayModel.id)
            )

            created["gateway_model:smart-chat"] = gateway_model_id is not None

            gateway_model = await session.scalar(
                select(GatewayModel).where(GatewayModel.alias == "smart-chat")
            )

            if gateway_model is None:
                raise RuntimeError("Unable to retrieve the gateway model.")

            # 5. Attach the mock model as the first routing target.
            target_id = await session.scalar(
                insert(RoutingPolicyTarget)
                .values(
                    routing_policy_id=policy.id,
                    provider_id=provider.id,
                    model_id=model.id,
                    priority=1,
                    is_enabled=True,
                )
                .on_conflict_do_nothing(
                    index_elements=[
                        RoutingPolicyTarget.routing_policy_id,
                        RoutingPolicyTarget.provider_id,
                        RoutingPolicyTarget.model_id,
                    ]
                )
                .returning(RoutingPolicyTarget.id)
            )

            created["routing_target:mock-chat-v1"] = target_id is not None

    return created


async def main() -> None:
    """Run the seed process from the command line."""

    try:
        results = await seed_database()

        print("\nDatabase initialization results")
        print("-" * 45)

        for record, was_created in results.items():
            status = "CREATED" if was_created else "ALREADY EXISTS"
            print(f"{status:15} {record}")

        print("-" * 45)
        print("Database seeding completed successfully.")

    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
